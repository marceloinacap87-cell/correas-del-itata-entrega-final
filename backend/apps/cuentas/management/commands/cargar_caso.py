"""Carga los datos del caso (docs/05_DATOS_SEMILLA.md). Es idempotente: se puede repetir.

Hoy carga usuarios, clientes, productos, 48 variantes, precios (HU-06), estaciones, tiempos
estándar y parámetros de planificación (HU-03, D-18), y los pedidos en curso de la Tabla B.11
(D-15). Cada incremento agrega aquí los datos de sus modelos (materiales, proveedores, bodega e
historial).
"""

import os
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.catalogo.models import (
    CanalPrecio,
    Color,
    LineaLista,
    ListaMateriales,
    Material,
    PrecioCliente,
    Producto,
    TipoMaterial,
    Unidad,
    Variante,
)
from apps.catalogo.services import precio_vigente
from apps.compras.models import DemandaHistorica, Proveedor, ProveedorMaterial
from apps.cuentas.models import Rol, Usuario
from apps.planificacion.models import Estacion, ParametrosPlanificacion, TiempoEstandar
from apps.ventas.models import (
    Canal,
    Cliente,
    EstadoPedido,
    LineaPedido,
    Pedido,
    TipoCliente,
)
from apps.ventas.rut import formatear_rut
from apps.ventas.services import siguiente_numero

DOMINIO = "talabarteriachillan.test"  # [S] correos de demostración (.test no se entrega)

USUARIOS = [
    ("rodrigo.sepulveda", "Rodrigo Sepúlveda", Rol.DUENO),
    ("carolina.riquelme", "Carolina Riquelme", Rol.ADMINISTRACION),
    ("luis.fuentes", "Luis Fuentes", Rol.OPERARIO),
    ("daniela.toro", "Daniela Toro", Rol.OPERARIO),
]
USUARIOS_DEMO = [
    *USUARIOS,
    ("finanzas.demo", "Finanzas de demostración", Rol.FINANZAS),
    ("produccion.demo", "Producción de demostración", Rol.JEFE_PRODUCCION),
    ("bodega.demo", "Bodega de demostración", Rol.JEFE_BODEGA),
    ("comercial.demo", "Comercial de demostración", Rol.JEFE_COMERCIAL),
]

# (código, tipo y ciudad, plazo de pago pactado, cupo en CLP, categoría [S])
CLIENTES = [
    ("CL-01", "Cadena de vestuario", "Concepción", 60, "8900000", "A"),
    ("CL-02", "Ropa de trabajo", "Los Ángeles", 60, "6500000", "A"),
    ("CL-03", "Distribuidor", "Talca", 30, "2700000", "B"),
    ("CL-04", "Agroferretería", "Chillán", 30, "1500000", "C"),
    ("CL-05", "Ferretería", "Linares", 30, "700000", "C"),
    ("CL-06", "Tienda de ropa", "Chillán", 30, "700000", "C"),
    ("CL-07", "Tienda huasa", "Parral", 30, "2100000", "B"),
    ("CL-08", "Asociación de rodeo", "San Carlos", 15, "300000", "C"),
    ("CL-09", "Agroservicios", "Bulnes", 30, "1700000", "B"),
    ("CL-10", "Regalos y turismo", "Pinto", 30, "900000", "C"),
]

RUT_BASE = 76_100_000  # RUT sintéticos con dígito verificador válido [S]

IVA = Decimal("1.19")
# (código, nombre, ancho, precio empresa neto, precio persona con IVA) [C]
PRODUCTOS = [
    ("C3-L", "3 cm lisa", 3, 9000, 13000),
    ("C4-L", "4 cm lisa", 4, 10000, 15000),
    ("C4-D", "4 cm doble costura", 4, 11000, 16500),
    ("C4-F", "4 cm con hebilla de fragua", 4, 13500, 20000),
]
LARGOS = [90, 100, 110, 120]
MEZCLA_LARGOS = [15, 35, 30, 20]  # % por largo [C]
VIGENCIA_PRECIOS = date(2026, 1, 1)  # [S]

# Tabla B.11: pedidos en curso al 2-nov-2026 (cliente, producto, color, cantidad, fecha) [C]
PEDIDOS_EN_CURSO = [
    ("CL-01", "C4-L", Color.NEGRO, 150, date(2026, 11, 16)),
    ("CL-02", "C4-D", Color.CAFE, 110, date(2026, 11, 17)),
    ("CL-04", "C3-L", Color.NEGRO, 50, date(2026, 11, 10)),
    ("CL-07", "C4-F", Color.CAFE, 60, date(2026, 11, 20)),
    ("CL-09", "C4-L", Color.CAFE, 110, date(2026, 11, 16)),
    ("CL-10", "C3-L", Color.MIEL, 50, date(2026, 11, 17)),
]
# Estaciones [C]: (orden, nombre, minutos por 100 correas, responsable). Mismos tiempos para los
# cuatro productos [S]; la preparación de 60 min va en la primera estación de cada persona [C].
ESTACIONES = [
    (1, "Corte", 33, "luis.fuentes"),
    (2, "Virado", 55, "luis.fuentes"),
    (3, "Descarnado", 55, "luis.fuentes"),
    (4, "Perforado", 155, "luis.fuentes"),
    (5, "Teñido", 167, "luis.fuentes"),
    (6, "Costura", 245, "daniela.toro"),
    (7, "Remachado", 167, "daniela.toro"),
    (8, "Control y empaque", 123, "rodrigo.sepulveda"),
]
PREPARACION_MIN = 60
VIGENCIA_TIEMPOS = date(2026, 1, 1)  # [S]

# Espacio de nombres fijo para derivar con uuid5 la clave de operación de cada pedido en curso:
# la misma entrada da siempre la misma clave, y así repetir la carga no duplica pedidos (RN-06).
# Materiales y stock al 2-nov-2026 (Tabla B.12) [C]. El hilo y tinte no se informa: 3 [S].
# (código, nombre, tipo, color, unidad, stock físico, tope mensual del proveedor)
MATERIALES = [
    ("CUE-NEG", "Cuero negro", TipoMaterial.CUERO, Color.NEGRO, Unidad.PIEL, "8", None),
    ("CUE-CAF", "Cuero café", TipoMaterial.CUERO, Color.CAFE, Unidad.PIEL, "5", None),
    ("CUE-MIE", "Cuero miel", TipoMaterial.CUERO, Color.MIEL, Unidad.PIEL, "2", None),
    ("HEB-EST", "Hebilla estándar", TipoMaterial.HEBILLA, "", Unidad.UNIDAD, "1000", None),
    ("HEB-FRA", "Hebilla de fragua", TipoMaterial.HEBILLA, "", Unidad.UNIDAD, "90", "200"),
    ("REM-PAS", "Remaches y pasadores", TipoMaterial.REMACHE, "", Unidad.UNIDAD, "3000", None),
    ("HIL-TIN", "Hilo y tinte", TipoMaterial.HILO, "", Unidad.UNIDAD, "3", None),
]

# Tabla B.12 y condiciones de proveedores del caso. Los nombres son genéricos.
PROVEEDORES = (
    (
        "Curtiembre, Santiago",
        "Crédito 60 días",
        20_000_000,
        ("CUE-NEG", "CUE-CAF", "CUE-MIE"),
        7,
        12,
        10,
        125_000,
        False,
    ),
    (
        "Distribuidor, Concepción",
        "Contado",
        None,
        ("CUE-NEG", "CUE-CAF", "CUE-MIE"),
        2,
        3,
        1,
        145_000,
        True,
    ),
    ("Importador, Santiago", "30 días", None, ("HEB-EST",), 15, 20, 500, 600, False),
    ("Tienda de herrajes, Santiago", "Contado", None, ("HEB-EST",), 4, 6, 100, 700, True),
    ("Herrero artesanal", "Contado", None, ("HEB-FRA",), 30, 30, 50, 1_100, False),
    ("Proveedor local, Chillán", "Contado", None, ("REM-PAS",), 3, 3, 1000, 50, False),
    ("Distribuidor, Santiago", "Contado", None, ("HIL-TIN",), 5, 8, 2, 50_000, False),
)
CUERO_POR_COLOR: dict[str, str] = {
    Color.NEGRO: "CUE-NEG",
    Color.CAFE: "CUE-CAF",
    Color.MIEL: "CUE-MIE",
}
# Correas por piel según el ancho (Tabla B.6, rendimiento actual) [D]; se guarda 1 / rendimiento.
CORREAS_POR_PIEL = {3: Decimal("36.3"), 4: Decimal("27.2")}
HOLGURA_CUERO = Decimal("5")  # RN-04
SEIS_DECIMALES = Decimal("0.000001")

# Demanda histórica mensual [C] (05_DATOS_SEMILLA.md). Nov. y dic. de 2026 son proyecciones del
# caso, no historia, y por eso no se cargan.
DEMANDA_POR_ANO = {
    2024: [405, 360, 420, 445, 515, 415, 410, 605, 890, 610, 675, 950],
    2025: [760, 640, 785, 820, 910, 730, 720, 1065, 1725, 1085, 1240, 1610],
    2026: [1220, 980, 1280, 1280, 1340, 1040, 1040, 1520, 2220, 1400],
}

ESPACIO_CLAVES = uuid.UUID("6f1c0c2e-4c1e-4a7b-9a51-0d6c1e1a2b3c")


def repartir_por_largo(cantidad: int) -> list[int]:
    """Reparte con la mezcla 15/35/30/20 % por resto mayor; la suma es exacta [S]."""
    exactos = [Decimal(cantidad * porcentaje) / 100 for porcentaje in MEZCLA_LARGOS]
    partes = [int(exacto) for exacto in exactos]
    restos = sorted(range(len(exactos)), key=lambda i: (-(exactos[i] - partes[i]), i))
    for i in restos[: cantidad - sum(partes)]:
        partes[i] += 1
    return partes


class Command(BaseCommand):
    """Comando `manage.py cargar_caso`; solo corre con DEBUG o con --forzar."""

    help = "Carga los datos del caso de Correas del Itata SpA (Talabartería Chillán), idempotente."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--forzar",
            action="store_true",
            help="Permite cargar el caso con DEBUG desactivado (preproducción o pruebas).",
        )

    @transaction.atomic
    def handle(self, *args: Any, **opciones: Any) -> None:
        """Carga todo en una transacción: si algo falla, no queda una carga a medias."""
        if not settings.DEBUG and not opciones["forzar"]:
            raise CommandError(
                "cargar_caso crea datos y cuentas de demostración; solo se ejecuta con "
                "DEBUG activo o con --forzar."
            )
        # La clave de prueba solo se lee del entorno, para que no quede en el historial.
        clave = os.environ.get("CLAVE_DEMO") or None
        clientes = self._cargar_clientes()
        usuarios = self._cargar_usuarios(clave)
        variantes = self._cargar_catalogo()
        estaciones = self._cargar_planificacion()
        listas = self._cargar_materiales()
        self._cargar_proveedores()
        meses = self._cargar_demanda()
        pedidos = self._cargar_pedidos_en_curso()
        self._cargar_tiempos_flujo()
        self._publicar_correas()
        self.stdout.write(
            self.style.SUCCESS(
                f"Caso cargado: {clientes} clientes, {usuarios} usuarios, {variantes} variantes, "
                f"{estaciones} estaciones, {listas} listas de materiales, "
                f"{meses} meses de demanda y {pedidos} pedidos en curso."
            )
        )
        if not clave:
            self.stdout.write(
                "Las cuentas no tienen clave. Asígnales una con "
                "'manage.py changepassword <correo>' o vuelve a cargar con CLAVE_DEMO."
            )

    def _publicar_correas(self) -> None:
        """Deja las correas del caso en la categoría "Correas", a la venta si cumplen HU-62."""
        from django.utils import timezone

        from apps.catalogo.catalogo_web import cumple_en_linea
        from apps.catalogo.models import Categoria, ModoVenta

        hoy = timezone.localdate()
        correas, _ = Categoria.objects.get_or_create(
            slug="correas", defaults={"nombre": "Correas", "orden": 1}
        )
        reales = Producto.objects.filter(es_prueba=False, activo=True, categoria__isnull=True)
        for orden, producto in enumerate(reales.order_by("codigo"), start=1):
            producto.categoria = correas
            producto.modo_venta = ModoVenta.EN_LINEA
            producto.orden = orden
            producto.publicado_web = cumple_en_linea(producto, hoy)
            producto.save(update_fields=["categoria", "modo_venta", "orden", "publicado_web"])

    def _cargar_clientes(self) -> int:
        """Crea o actualiza los 10 clientes empresa por su código (D-10)."""
        for indice, (codigo, tipo, ciudad, plazo, cupo, categoria) in enumerate(CLIENTES, 1):
            Cliente.objects.update_or_create(
                codigo=codigo,
                defaults={
                    "rut": formatear_rut(RUT_BASE + indice),
                    "razon_social": f"{tipo} {ciudad}",
                    "giro": tipo,
                    "ciudad": ciudad,
                    "tipo": TipoCliente.EMPRESA,
                    "plazo_pago_dias": plazo,
                    "cupo_credito": Decimal(cupo),
                    "categoria": categoria,
                },
            )
        return len(CLIENTES)

    def _cargar_usuarios(self, clave: str | None) -> int:
        """Crea o actualiza las cuentas internas; la clave solo cambia si se entregó una."""
        perfiles = USUARIOS_DEMO if getattr(settings, "ES_DEMO_LOCAL", False) else USUARIOS
        for alias, nombre, rol in perfiles:
            correo = f"{alias}@{DOMINIO}"
            usuario = Usuario.objects.filter(correo=correo).first()
            if usuario is None:
                Usuario.objects.create_user(
                    correo=correo,
                    password=clave,
                    nombre=nombre,
                    rol=rol,
                    is_staff=rol == Rol.DUENO,
                    is_superuser=rol == Rol.DUENO,
                )
            else:
                usuario.nombre = nombre
                if clave:
                    usuario.set_password(clave)
                usuario.save()
        return len(perfiles)

    def _cargar_catalogo(self) -> int:
        """Crea productos, variantes y precios generales; el de consumidor se guarda neto."""
        for codigo, nombre, ancho, precio_empresa, precio_persona in PRODUCTOS:
            producto, _ = Producto.objects.update_or_create(
                codigo=codigo, defaults={"nombre": nombre, "ancho_cm": ancho, "activo": True}
            )
            for color in Color.values:
                for largo in LARGOS:
                    Variante.objects.get_or_create(producto=producto, color=color, largo_cm=largo)
            neto_persona = (Decimal(precio_persona) / IVA).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            for canal, neto in (
                (CanalPrecio.EMPRESA, Decimal(precio_empresa)),
                (CanalPrecio.CONSUMIDOR, neto_persona),
            ):
                PrecioCliente.objects.update_or_create(
                    producto=producto,
                    canal=canal,
                    cliente=None,
                    vigente_desde=VIGENCIA_PRECIOS,
                    defaults={"precio_neto": neto, "motivo": "Carga inicial del caso"},
                )
        return Variante.objects.count()

    def _cargar_pedidos_en_curso(self) -> int:
        """Pedidos ya confirmados antes del sistema; entran por carga, no por el flujo normal.

        Se cargan confirmados y con la fecha pedida como comprometida (D-15). Devuelve el total
        de la Tabla B.11, no solo los creados en esta ejecución.
        """
        dueno = Usuario.objects.get(correo=f"{USUARIOS[0][0]}@{DOMINIO}")
        for codigo_cliente, codigo_producto, color, cantidad, fecha in PEDIDOS_EN_CURSO:
            clave = uuid.uuid5(ESPACIO_CLAVES, f"{codigo_cliente}-{codigo_producto}-{color}")
            if Pedido.objects.filter(clave_operacion=clave).exists():
                continue
            producto = Producto.objects.get(codigo=codigo_producto)
            pedido = Pedido.objects.create(
                numero=siguiente_numero(),
                cliente=Cliente.objects.get(codigo=codigo_cliente),
                canal=Canal.TELEFONO,
                estado=EstadoPedido.CONFIRMADO,
                fecha_solicitada=fecha,
                fecha_comprometida=fecha,
                clave_operacion=clave,
                creado_por=dueno,
            )
            precio = precio_vigente(producto, pedido.cliente, fecha)
            for largo, parte in zip(LARGOS, repartir_por_largo(cantidad), strict=True):
                if parte:
                    LineaPedido.objects.create(
                        pedido=pedido,
                        variante=Variante.objects.get(
                            producto=producto, color=color, largo_cm=largo
                        ),
                        cantidad=parte,
                        precio_neto=precio,
                    )
        return len(PEDIDOS_EN_CURSO)

    def _cargar_planificacion(self) -> int:
        """Crea las estaciones con su responsable y los tiempos estándar de cada producto."""
        # Se llama solo por su efecto: crea la fila única de parámetros si aún no existe.
        ParametrosPlanificacion.vigentes()
        responsables_vistos: set[str] = set()
        # Los productos de prueba del catálogo web (HU-79) no se programan en el taller.
        productos = list(Producto.objects.filter(es_prueba=False))
        for orden, nombre, minutos, alias in ESTACIONES:
            responsable = Usuario.objects.get(correo=f"{alias}@{DOMINIO}")
            estacion, _ = Estacion.objects.update_or_create(
                orden=orden, defaults={"nombre": nombre, "responsable": responsable}
            )
            primera = alias not in responsables_vistos
            responsables_vistos.add(alias)
            for producto in productos:
                TiempoEstandar.objects.update_or_create(
                    estacion=estacion,
                    producto=producto,
                    vigente_desde=VIGENCIA_TIEMPOS,
                    defaults={
                        "minutos_100u": Decimal(minutos),
                        "preparacion_min": Decimal(PREPARACION_MIN if primera else 0),
                    },
                )
        return len(ESTACIONES)

    def _cargar_materiales(self) -> int:
        """Materiales con el stock de la Tabla B.12 y la versión 1 de la lista de cada variante.

        El stock se fija directo solo en la carga inicial: desde I2 cambia con movimientos de
        inventario (HU-10). Una variante que ya tiene lista activa no se toca, para no pisar
        versiones que el dueño haya creado después.
        """
        for codigo, nombre, tipo, color, unidad, fisico, tope in MATERIALES:
            Material.objects.update_or_create(
                codigo=codigo,
                defaults={
                    "nombre": nombre,
                    "tipo": tipo,
                    "color": color,
                    "unidad": unidad,
                    "tope_mensual": Decimal(tope) if tope else None,
                },
                # El stock solo se fija al crear: repetir la carga no pisa saldos ya movidos.
                create_defaults={
                    "nombre": nombre,
                    "tipo": tipo,
                    "color": color,
                    "unidad": unidad,
                    "stock_fisico": Decimal(fisico),
                    "tope_mensual": Decimal(tope) if tope else None,
                },
            )
        materiales = Material.objects.in_bulk(field_name="codigo")

        for variante in Variante.objects.filter(producto__es_prueba=False).select_related(
            "producto"
        ):
            if variante.listas.filter(activa=True).exists():
                continue
            if variante.color not in CUERO_POR_COLOR:
                # Un color nuevo (HU-64) no tiene cuero en el caso: su lista la crea el dueño.
                continue
            producto = variante.producto
            cuero = (Decimal(1) / CORREAS_POR_PIEL[producto.ancho_cm]).quantize(SEIS_DECIMALES)
            hebilla = "HEB-FRA" if producto.codigo == "C4-F" else "HEB-EST"
            componentes = [
                (CUERO_POR_COLOR[variante.color], cuero, HOLGURA_CUERO),
                (hebilla, Decimal(1), Decimal(0)),
                ("REM-PAS", Decimal(2), Decimal(0)),
                ("HIL-TIN", Decimal("0.0010"), Decimal(0)),  # una unidad rinde unas 1.000 correas
            ]
            lista = ListaMateriales.objects.create(
                variante=variante,
                version=1,
                vigente_desde=VIGENCIA_TIEMPOS,
                activa=True,
                motivo="Carga inicial del caso",
            )
            LineaLista.objects.bulk_create(
                LineaLista(
                    lista=lista, material=materiales[codigo], cantidad=cantidad, holgura_pct=holgura
                )
                for codigo, cantidad, holgura in componentes
            )

        return ListaMateriales.objects.filter(activa=True).count()

    def _cargar_demanda(self) -> int:
        """Historial mensual de correas vendidas, base de la proyección (HU-19, CU-10)."""
        for ano, meses in DEMANDA_POR_ANO.items():
            for mes, correas in enumerate(meses, start=1):
                DemandaHistorica.objects.get_or_create(
                    periodo=date(ano, mes, 1), defaults={"correas": correas}
                )
        return DemandaHistorica.objects.count()

    def _cargar_proveedores(self) -> None:
        materiales = Material.objects.in_bulk(field_name="codigo")
        for nombre, pago, cupo, codigos, plazo, peak, lote, precio, respaldo in PROVEEDORES:
            proveedor, _ = Proveedor.objects.get_or_create(
                nombre=nombre, defaults={"condicion_pago": pago, "cupo_credito": cupo}
            )
            for codigo in codigos:
                ProveedorMaterial.objects.get_or_create(
                    proveedor=proveedor,
                    material=materiales[codigo],
                    defaults={
                        "plazo_dias": plazo,
                        "plazo_peak_dias": peak,
                        "lote_minimo": lote,
                        "precio_neto": precio,
                        "es_respaldo": respaldo,
                    },
                )

    def _cargar_tiempos_flujo(self) -> None:
        """Tiempos de referencia [S] por etapa del flujo integrado (05_DATOS_SEMILLA.md, HU-110)."""
        from apps.flujo.etapas import Etapa
        from apps.flujo.models import TiempoReferencia

        semilla: tuple[tuple[str, int], ...] = (
            (Etapa.EVALUACION, 8),
            (Etapa.MATERIALES, 8),
            (Etapa.APROBACION, 24),
            (Etapa.ORDEN, 8),
            (Etapa.FABRICACION, 72),
            (Etapa.RECEPCION, 8),
            (Etapa.ENTREGA, 24),
            (Etapa.FACTURACION, 24),
        )
        for etapa, horas in semilla:
            TiempoReferencia.objects.get_or_create(etapa=etapa, defaults={"horas": horas})
