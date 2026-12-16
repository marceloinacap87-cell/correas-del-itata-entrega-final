"""Carga el histórico y el pedido inicial de defensa en PostgreSQL."""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.catalogo.models import Color, Material, Variante
from apps.compras.models import DemandaHistorica
from apps.cuentas.management.commands.cargar_caso import LARGOS, repartir_por_largo
from apps.cuentas.models import Usuario
from apps.sitio.flujo_defensa import (
    PEDIDOS,
    VERSION,
    asignar_estaciones,
    clave_defensa,
    preparar_compras,
    preparar_flujo,
    preparar_motor,
    preparar_stock,
)
from apps.sitio.historico_demo import configuracion, importar_legado_sintetico, plan_historico
from apps.sitio.perfiles_defensa import DOMINIO, PERFILES, preparar_perfiles
from apps.ventas.models import Canal, Cliente, Pedido, TipoCliente
from apps.ventas.services import LineaSolicitada, registrar_pedido

DATOS_FISCALES_SIMULADOS = {
    "rut": "66666666-6",
    "giro": "Comercio de artículos de cuero",
    "direccion": "Dirección ficticia para evaluación",
}


class Command(BaseCommand):
    help = "Previsualiza o carga el histórico sintético y un pedido inicial de defensa."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true")
        parser.add_argument("--inspeccionar", action="store_true")
        parser.add_argument("--crear-perfiles", action="store_true")
        parser.add_argument(
            "--clave-compartida",
            action="store_true",
            help=(
                "Asigna la clave compartida (variable CLAVE_PERFILES_DEMO) únicamente a las "
                "cuentas de evaluación del cargador."
            ),
        )
        parser.add_argument("--flujo", action="store_true")
        parser.add_argument("--stock-evaluacion", action="store_true")
        parser.add_argument("--asignar-estaciones", action="store_true")
        parser.add_argument("--facturacion-simulada", action="store_true")
        parser.add_argument("--base", help="Nombre exacto de la base confirmada por PostgreSQL.")
        parser.add_argument(
            "--actor", help="Correo de una cuenta activa autorizada para registrar pedidos."
        )

    def handle(self, *args, **options):
        if options["clave_compartida"] and not options["crear_perfiles"]:
            raise CommandError("--clave-compartida requiere --crear-perfiles.")
        if options["inspeccionar"]:
            if options["aplicar"]:
                raise CommandError("Usa --inspeccionar por separado de --aplicar.")
            self._inspeccionar(options["base"])
            return
        config = {**configuracion(), "version": VERSION}
        plan = plan_historico(config)
        ventas = [encargo for encargo in plan if not encargo.cancelado]
        self.stdout.write(
            f"{VERSION}: {ventas[0].periodo:%Y-%m} a {ventas[-1].periodo:%Y-%m}; "
            f"{len(ventas)} entregas, {sum(e.cantidad for e in ventas)} unidades, "
            f"{len(plan) - len(ventas)} cancelaciones."
        )
        if not options["aplicar"]:
            if options["crear_perfiles"]:
                self.stdout.write(
                    "Cuentas previstas: " + ", ".join(f"{p[0]}@{DOMINIO}" for p in PERFILES)
                )
            if options["flujo"]:
                casos = sorted((1, *PEDIDOS, *((11,) if options["facturacion_simulada"] else ())))
                self.stdout.write("Pedidos previstos: " + ", ".join(f"DEF-{n:02d}" for n in casos))
                self.stdout.write("Compras C-01 a C-03. Motor M-01 y M-02.")
            self.stdout.write("Vista previa del plan. No se abrió una conexión a PostgreSQL.")
            return
        if not options["base"] or not (options["actor"] or options["crear_perfiles"]):
            raise CommandError("Indica --base y --actor, o --base y --crear-perfiles.")
        if options["flujo"] and not options["crear_perfiles"]:
            raise CommandError("--flujo requiere --crear-perfiles para validar sus responsables.")
        if (options["stock_evaluacion"] or options["asignar_estaciones"]) and not options["flujo"]:
            raise CommandError("--stock-evaluacion y --asignar-estaciones requieren --flujo.")
        if options["facturacion_simulada"] and (
            not options["flujo"]
            or settings.OPENFACTURA_MODO != "falso"
            or not settings.OPENFACTURA_SIMULACION_HABILITADA
        ):
            raise CommandError(
                "--facturacion-simulada requiere --flujo y OpenFactura falso habilitado."
            )
        if options["flujo"] and settings.EMAIL_BACKEND not in {
            "django.core.mail.backends.locmem.EmailBackend",
            "django.core.mail.backends.dummy.EmailBackend",
            "django.core.mail.backends.console.EmailBackend",
        }:
            raise CommandError("--flujo requiere un backend de correo sin entrega externa.")
        if connection.vendor != "postgresql":
            raise CommandError("La escritura requiere PostgreSQL.")
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT current_database()")
                    if cursor.fetchone()[0] != options["base"]:
                        raise CommandError("La base conectada no coincide con --base.")
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [621_202_611])
                creados, numeros, compras, versiones = self._cargar(plan, config, options)
        except ValidationError as error:
            raise CommandError(f"Carga revertida. {'; '.join(error.messages)}") from None
        except (DatabaseError, PermissionDenied) as error:
            raise CommandError(
                f"Carga revertida ({type(error).__name__}). "
                "Comprueba conexión, migraciones y datos maestros."
            ) from error
        self.stdout.write(f"Histórico: {creados} pedidos nuevos.")
        for caso, numero in numeros.items():
            self.stdout.write(f"DEF-{caso:02d}: pedido N° {numero}")
        for caso, orden_id in compras.items():
            self.stdout.write(f"{caso}: orden de compra #{orden_id}")
        for caso, version_id in versiones.items():
            self.stdout.write(f"{caso}: ejecución predictiva #{version_id}")

    def _inspeccionar(self, base):
        if connection.vendor != "postgresql":
            raise CommandError("Configura la conexión PostgreSQL de la aplicación.")
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
                    cursor.execute("SELECT current_database()")
                    actual = cursor.fetchone()[0]
                if base and base != actual:
                    raise CommandError("La base conectada no coincide con --base.")
                self.stdout.write(f"Base PostgreSQL: {actual}.")
                cuentas = Usuario.objects.filter(correo__iendswith=f"@{DOMINIO}").count()
                self.stdout.write(
                    f"Pedidos existentes: {Pedido.objects.count()}. "
                    f"Cuentas de evaluación: {cuentas}."
                )
                for codigo, saldo in (
                    Material.objects.filter(
                        codigo__in=("CUE-NEG", "HEB-EST", "HEB-FRA", "REM-PAS", "HIL-TIN")
                    )
                    .order_by("codigo")
                    .values_list("codigo", "stock_fisico")
                ):
                    self.stdout.write(f"{codigo}: stock físico {saldo}")
        except DatabaseError:
            raise CommandError(
                "No se pudo inspeccionar PostgreSQL. Comprueba conexión y migraciones."
            ) from None

    def _cargar(self, plan, config, options):
        variantes = {
            variante.largo_cm: variante
            for variante in Variante.objects.select_related("producto").filter(
                producto__codigo="C4-L", color=Color.NEGRO, largo_cm__in=LARGOS
            )
        }
        if set(variantes) != set(LARGOS):
            raise CommandError("Faltan las variantes negras C4-L del catálogo.")

        empresas = []
        for indice in range(1, 11):
            nombre = f"Evaluación Correas del Itata {indice:02d}"
            empresa, _ = Cliente.objects.get_or_create(
                codigo=f"DEF-E{indice:02d}",
                defaults={"razon_social": nombre, "tipo": TipoCliente.EMPRESA, "ciudad": "Chillán"},
            )
            rut_permitido = DATOS_FISCALES_SIMULADOS["rut"] if indice == 1 else None
            if (
                empresa.tipo != TipoCliente.EMPRESA
                or empresa.razon_social != nombre
                or empresa.rut not in (None, rut_permitido)
            ):
                raise CommandError(f"El código {empresa.codigo} está ocupado por otro cliente.")
            empresas.append(empresa)
        if options["facturacion_simulada"] and not empresas[0].rut:
            for campo, valor in DATOS_FISCALES_SIMULADOS.items():
                setattr(empresas[0], campo, valor)
            empresas[0].save(update_fields=list(DATOS_FISCALES_SIMULADOS))
        perfiles = (
            preparar_perfiles(empresas[0], clave_compartida=options["clave_compartida"])
            if options["crear_perfiles"]
            else {}
        )
        correo = options["actor"]
        actor = (
            Usuario.objects.filter(correo__iexact=correo, is_active=True).first()
            if correo
            else perfiles["dueno"]
        )
        if actor is None or not actor.has_perm("ventas.registrar_pedido"):
            raise CommandError("--actor requiere una cuenta activa con permiso de registro.")
        consumidor = Cliente.objects.filter(codigo="DEF-CONS").first()
        if consumidor and (
            consumidor.tipo != TipoCliente.CONSUMIDOR
            or consumidor.razon_social != "Consumidor histórico de demostración"
            or consumidor.rut
        ):
            raise CommandError("El código DEF-CONS está ocupado por otro cliente.")

        demanda = {}
        for encargo in plan:
            if not encargo.cancelado:
                demanda[encargo.periodo] = demanda.get(encargo.periodo, 0) + encargo.cantidad
        for periodo, correas in demanda.items():
            fila, _ = DemandaHistorica.objects.get_or_create(
                periodo=periodo, defaults={"correas": correas}
            )
            if fila.correas != correas:
                raise CommandError(f"La referencia de {periodo:%Y-%m} difiere del diseño.")

        pedido = registrar_pedido(
            usuario=actor,
            cliente=empresas[0],
            canal=Canal.TELEFONO,
            lineas=[
                LineaSolicitada(variantes[largo], cantidad)
                for largo, cantidad in zip(LARGOS, repartir_por_largo(100), strict=True)
            ],
            clave_operacion=clave_defensa(1),
            fecha_solicitada=timezone.localdate() + timedelta(days=10),
        ).pedido
        numeros = {1: pedido.numero}
        compras = {}
        versiones = {}
        if options["stock_evaluacion"]:
            preparar_stock(perfiles["bodega"])
        if options["asignar_estaciones"]:
            asignar_estaciones(perfiles)
        if options["flujo"]:
            numeros.update(
                preparar_flujo(
                    perfiles,
                    empresas[0],
                    variantes[100],
                    facturacion_simulada=options["facturacion_simulada"],
                )
            )
            compras = preparar_compras(perfiles)
        creados = importar_legado_sintetico(
            plan, config=config, actor=actor, empresas=empresas, codigo_consumidor="DEF-CONS"
        )
        if options["flujo"]:
            versiones = preparar_motor(perfiles["dueno"], min(demanda), max(demanda))
        return creados, numeros, compras, versiones
