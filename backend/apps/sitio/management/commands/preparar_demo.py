"""Prepara únicamente la base local separada de demostración."""

import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction
from django.utils import timezone

from apps.catalogo.catalogo_web import productos_en_linea
from apps.catalogo.models import Categoria, Color, Material, Producto, Variante
from apps.sitio.clave_demo import CLAVE_PERFILES

CLAVE_PEDIDO_DEMO_FLUJO = uuid.UUID("71d14b38-82b6-4d04-9c4f-2a58c8a2f111")
CANTIDAD_PEDIDO_DEMO_FLUJO = 100
PRODUCTO_PEDIDO_DEMO_FLUJO = "C4-L"
COLOR_PEDIDO_DEMO_FLUJO = Color.NEGRO
STOCK_MINIMO_DEMO_FLUJO: tuple[tuple[str, Decimal], ...] = (
    ("CUE-NEG", Decimal("15")),
    ("HEB-EST", Decimal("500")),
    ("REM-PAS", Decimal("1500")),
    ("HIL-TIN", Decimal("3")),
)


class Command(BaseCommand):
    help = "Carga el ejemplo en la base separada; usar --settings=config.settings.demo."

    def handle(self, *args, **options):
        destino = Path(settings.BASE_DIR) / "datos_demo" / "catalogo.sqlite3"
        actual = settings.DATABASES["default"]
        if (
            not getattr(settings, "ES_DEMO_LOCAL", False)
            or actual["ENGINE"] != "django.db.backends.sqlite3"
            or Path(actual["NAME"]).resolve() != destino.resolve()
        ):
            raise CommandError("Este comando solo admite config.settings.demo y su base separada.")
        destino.parent.mkdir(parents=True, exist_ok=True)
        call_command("migrate", interactive=False, verbosity=0)
        # La ruta y el motor ya se comprobaron: permite demo HTTPS con DEBUG=False.
        call_command("cargar_caso", forzar=True, stdout=self.stdout)
        call_command("cargar_catalogo_demo", forzar=True, stdout=self.stdout)
        from apps.cuentas.models import Rol, Usuario
        from apps.privacidad.services import publicar, vigente

        self._preparar_perfiles(destino.parent)
        call_command("configurar_accesos_demo", stdout=self.stdout)

        if not vigente():
            actor = Usuario.objects.filter(rol=Rol.DUENO).first()
            if actor:
                publicar(
                    actor=actor,
                    version="demo-hu80-v1",
                    demostracion=True,
                    resumen="Ejemplo local de política versionada",
                    texto=(
                        "POLÍTICA DE DEMOSTRACIÓN — no aprobada para producción.\n\n"
                        f"Responsable de prueba: {settings.RAZON_SOCIAL}. "
                        f"Contacto: {settings.CORREO_CONTACTO}.\n\n"
                        "Google identifica tu cuenta con nombre, correo e identificador. "
                        "No leemos tu bandeja ni guardamos tokens de acceso. "
                        "No usamos el perfil para publicidad. Gmail, cuando está habilitado, "
                        "procesa mensajes de verificación y avisos transaccionales.\n\n"
                        "Puedes solicitar tus derechos desde Mi cuenta o por correo. "
                        "La conservación, los fundamentos por tratamiento, proveedores y "
                        "transferencias requieren definición empresarial y revisión jurídica "
                        "antes de publicar. Los pedidos y documentos no se eliminan "
                        "al cerrar la cuenta."
                    ),
                )
        # Toda esta base es sintética, también las correas programables del caso.
        Producto.objects.update(es_prueba=True)
        Categoria.objects.update(es_prueba=True)
        call_command("cargar_historico_demo", stdout=self.stdout)
        pedido_flujo = self._preparar_pedido_flujo()
        self.stdout.write(
            f"Pedido de demostración del flujo integrado: N° {pedido_flujo.numero} "
            f"({CANTIDAD_PEDIDO_DEMO_FLUJO} correas {PRODUCTO_PEDIDO_DEMO_FLUJO}, "
            f"estado {pedido_flujo.get_estado_display()})."
        )
        self.stdout.write(self.style.SUCCESS(f"Base de prueba preparada: {destino}"))
        aviso_correo = (
            "Gmail real habilitado: los flujos de correo pueden enviar mensajes."
            if settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
            else "No se envían correos reales."
        )
        self.stdout.write(
            f"{Producto.objects.filter(publicado_web=True).count()} artículos publicados. "
            f"{len(productos_en_linea(timezone.localdate()))} con compra simulada. "
            f"Pagos y documentos simulados. {aviso_correo}"
        )

    def _preparar_perfiles(self, directorio):
        """Crea los perfiles; configurar_accesos_demo normaliza después sus claves."""
        from allauth.account.models import EmailAddress

        from apps.cuentas.management.commands.cargar_caso import DOMINIO, USUARIOS_DEMO
        from apps.cuentas.models import Rol, Usuario
        from apps.cuentas.roles import asignar_rol
        from apps.ventas.models import Cliente

        archivo = directorio / "clave_perfiles.txt"
        if not archivo.exists():
            archivo.write_text(CLAVE_PERFILES, encoding="utf-8")
        clave = archivo.read_text(encoding="utf-8").strip()
        cliente_empresa = Cliente.objects.get(codigo="CL-01")
        if not cliente_empresa.direccion:
            cliente_empresa.direccion = "Calle de Demostración 100"
            cliente_empresa.save(update_fields=["direccion"])
        perfiles = [(*perfil, None) for perfil in USUARIOS_DEMO]
        perfiles.extend(
            [
                (
                    "cliente.empresa",
                    "Cliente empresa de prueba",
                    Rol.CLIENTE_EMPRESA,
                    cliente_empresa,
                ),
                ("consumidor", "Consumidor de prueba", Rol.CONSUMIDOR, None),
            ]
        )
        for alias, nombre, rol, cliente in perfiles:
            usuario, creado = Usuario.objects.get_or_create(
                correo=f"{alias}@{DOMINIO}",
                defaults={"nombre": nombre, "rol": rol, "cliente": cliente},
            )
            if creado or not usuario.password or not usuario.has_usable_password():
                usuario.set_password(clave)
                usuario.save(update_fields=["password"])
            EmailAddress.objects.get_or_create(
                user=usuario,
                email=usuario.correo,
                defaults={"verified": True, "primary": True},
            )
            acceso = "/equipo/ingresar/" if usuario.es_trabajador else "/ingresar/"
            self.stdout.write(f"{usuario.get_rol_display()}: {usuario.correo} — {acceso}")
        administracion = Usuario.objects.get(correo=f"carolina.riquelme@{DOMINIO}")
        dueno = Usuario.objects.filter(rol=Rol.DUENO, is_active=True).first()
        if dueno and not administracion.asignaciones_rol.filter(rol=Rol.JEFE_COMERCIAL).exists():
            asignar_rol(
                dueno, administracion, Rol.JEFE_COMERCIAL, "Ejemplo de dos roles de la demo"
            )
        self.stdout.write(f"Clave inicial de los perfiles de prueba: {archivo}")
        self.stdout.write(
            "Demo de presentación: acceso directo con correo y la clave de la variable "
            "CLAVE_PERFILES_DEMO."
        )

    @transaction.atomic
    def _preparar_pedido_flujo(self):
        """Crea de forma idempotente el pedido de 100 correas de CL-01 en EVALUADO (CA-111.1)."""
        from apps.catalogo.services import precio_vigente
        from apps.cuentas.management.commands.cargar_caso import (
            DOMINIO,
            LARGOS,
            repartir_por_largo,
        )
        from apps.cuentas.models import Bitacora, Rol, Usuario
        from apps.cuentas.services import registrar
        from apps.ventas.models import Canal, Cliente, EstadoPedido, LineaPedido, Pedido
        from apps.ventas.services import siguiente_numero

        for codigo_mat, minimo in STOCK_MINIMO_DEMO_FLUJO:
            material = Material.objects.select_for_update().filter(codigo=codigo_mat).first()
            if material is not None and material.stock_fisico < minimo:
                material.stock_fisico = minimo
                material.save(update_fields=["stock_fisico"])

        existente = Pedido.objects.filter(clave_operacion=CLAVE_PEDIDO_DEMO_FLUJO).first()
        if existente is not None:
            return existente

        hoy = timezone.localdate()
        cliente = Cliente.objects.get(codigo="CL-01")
        producto = Producto.objects.get(codigo=PRODUCTO_PEDIDO_DEMO_FLUJO)
        comercial = (
            Usuario.objects.filter(correo=f"comercial.demo@{DOMINIO}").first()
            or Usuario.objects.filter(rol=Rol.JEFE_COMERCIAL, is_active=True).first()
            or Usuario.objects.filter(rol=Rol.DUENO, is_active=True).first()
        )
        cliente_usuario = (
            Usuario.objects.filter(correo=f"cliente.empresa@{DOMINIO}").first() or comercial
        )
        fecha_solicitada = hoy + timedelta(days=10)
        fecha_sugerida = hoy + timedelta(days=7)

        pedido = Pedido.objects.create(
            numero=siguiente_numero(),
            cliente=cliente,
            canal=Canal.PORTAL,
            estado=EstadoPedido.EVALUADO,
            prioridad=1,
            fecha_solicitada=fecha_solicitada,
            fecha_sugerida=fecha_sugerida,
            limitante="capacidad",
            clave_operacion=CLAVE_PEDIDO_DEMO_FLUJO,
            creado_por=cliente_usuario,
        )
        precio = precio_vigente(producto, cliente, hoy)
        if precio is None:
            precio = Decimal("10000")
        for largo, parte in zip(
            LARGOS, repartir_por_largo(CANTIDAD_PEDIDO_DEMO_FLUJO), strict=True
        ):
            if parte:
                LineaPedido.objects.create(
                    pedido=pedido,
                    variante=Variante.objects.get(
                        producto=producto, color=COLOR_PEDIDO_DEMO_FLUJO, largo_cm=largo
                    ),
                    cantidad=parte,
                    precio_neto=precio,
                )
        if not Bitacora.objects.filter(
            entidad="ventas.pedido",
            entidad_id=str(pedido.pk),
            accion="solicitar_pedido",
        ).exists():
            registrar(
                cliente_usuario,
                "solicitar_pedido",
                pedido,
                motivo="Pedido de demostración del flujo integrado (100 correas CL-01).",
            )
        if not Bitacora.objects.filter(
            entidad="ventas.pedido",
            entidad_id=str(pedido.pk),
            accion="evaluar_pedido",
        ).exists():
            registrar(
                comercial,
                "evaluar_pedido",
                pedido,
                motivo=f"Fecha sugerida {fecha_sugerida:%d-%m-%Y}. Limitante: capacidad.",
            )
        return pedido
