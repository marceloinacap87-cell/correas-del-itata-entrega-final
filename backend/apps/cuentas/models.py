"""Usuario propio (correo como identificador y rol) y bitácora de acciones críticas."""

from typing import Any, ClassVar

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, URLValidator
from django.db import models, router, transaction
from django.utils.crypto import salted_hmac

# Largos de los campos de texto de la bitácora; `services.registrar` los valida antes de insertar.
MAX_ACCION = 50
MAX_ENTIDAD = 50
MAX_MOTIVO = 200


class Rol(models.TextChoices):
    """Perfil de acceso que puede ejercer un usuario."""

    DUENO = "dueno", "Dueño"
    ADMINISTRACION = "administracion", "Administración"
    OPERARIO = "operario", "Operario"
    CLIENTE_EMPRESA = "cliente_empresa", "Cliente empresa"
    CONSUMIDOR = "consumidor", "Consumidor"
    FINANZAS = "finanzas", "Finanzas"
    JEFE_PRODUCCION = "jefe_produccion", "Jefe de producción"
    JEFE_BODEGA = "jefe_bodega", "Jefe de bodega"
    JEFE_COMERCIAL = "jefe_comercial", "Jefe comercial"


ROLES_SECCION = frozenset({Rol.FINANZAS, Rol.JEFE_PRODUCCION, Rol.JEFE_BODEGA, Rol.JEFE_COMERCIAL})
ROLES_INTERNOS = frozenset({Rol.DUENO, Rol.ADMINISTRACION}) | ROLES_SECCION
ROLES_CON_SEGUNDO_FACTOR = frozenset({Rol.DUENO, Rol.ADMINISTRACION, Rol.FINANZAS})
# Accesos separados (HU-72): los trabajadores entran por /equipo/ingresar/ y los clientes por
# /ingresar/. El registro y Google solo crean cuentas de cliente.
ROLES_TRABAJADORES = ROLES_INTERNOS | {Rol.OPERARIO}
ROLES_CLIENTES = frozenset({Rol.CLIENTE_EMPRESA, Rol.CONSUMIDOR})


class UsuarioManager(BaseUserManager["Usuario"]):
    """Crea usuarios identificados por correo, sin nombre de usuario."""

    use_in_migrations = True

    def _crear(self, correo: str, clave: str | None, **campos: Any) -> "Usuario":
        """Crea y valida el usuario; sin clave, queda con una clave inutilizable."""
        if not correo:
            raise ValueError("El correo es obligatorio.")
        # normalize_email solo pasa a minúsculas el dominio; el correo completo se guarda en
        # minúsculas para que el ingreso no dependa de cómo se escribió.
        usuario = self.model(correo=self.normalize_email(correo).lower(), **campos)
        if clave:
            usuario.set_password(clave)
        else:
            usuario.set_unusable_password()
        usuario.full_clean(exclude=["password"])
        usuario.save(using=self._db)
        return usuario

    def create_user(self, correo: str, password: str | None = None, **campos: Any) -> "Usuario":
        campos.setdefault("is_staff", False)
        campos.setdefault("is_superuser", False)
        return self._crear(correo, password, **campos)

    def create_superuser(
        self, correo: str, password: str | None = None, **campos: Any
    ) -> "Usuario":
        # Un superusuario tiene todos los permisos: solo puede ser dueño.
        if campos.setdefault("rol", Rol.DUENO) != Rol.DUENO:
            raise ValueError("Un superusuario solo puede tener el rol de dueño.")
        campos.update(is_staff=True, is_superuser=True)
        return self._crear(correo, password, **campos)


class Usuario(AbstractUser):
    """Persona con acceso. `is_active` corresponde al campo `activo` del modelo lógico (D-11).

    El correo reemplaza al nombre de usuario y `nombre` a `first_name` y `last_name`.
    """

    username = None  # type: ignore[assignment]
    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]
    email = None  # type: ignore[assignment]

    correo = models.EmailField("correo", max_length=150, unique=True)
    nombre = models.CharField("nombre", max_length=120)
    rol = models.CharField("rol", max_length=20, choices=Rol.choices)
    cliente = models.ForeignKey(
        "ventas.Cliente",
        verbose_name="cliente asociado",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="usuarios",
    )
    # Cliente consumidor con el que la cuenta compra en la tienda (HU-73). Se crea con el primer
    # encargo y no cambia al aprobarse una cuenta mayorista: el cliente empresa va en `cliente`.
    cliente_tienda = models.ForeignKey(
        "ventas.Cliente",
        verbose_name="cliente de la tienda",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="usuarios_tienda",
    )
    # HU-69: cuándo aceptó la política de privacidad al crear su cuenta de cliente.
    privacidad_aceptada_en = models.DateTimeField(
        "aceptó la política de privacidad", null=True, blank=True, editable=False
    )
    # Campo técnico (D-22): entra en el hash de sesión. Al incrementarlo, Django invalida todas
    # las sesiones abiertas del usuario (por ejemplo, la de una tablet perdida, CU-28).
    mayoria_edad_declarada_en = models.DateTimeField(null=True, blank=True, editable=False)
    version_sesion = models.PositiveIntegerField("versión de sesión", default=0, editable=False)

    USERNAME_FIELD = "correo"
    EMAIL_FIELD = "correo"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["nombre", "rol"]  # type: ignore[misc]

    objects: ClassVar[UsuarioManager] = UsuarioManager()  # type: ignore[assignment]

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=~models.Q(rol="cliente_empresa") | models.Q(cliente__isnull=False),
                name="cliente_empresa_con_cliente",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.nombre} <{self.correo}>"

    def get_full_name(self) -> str:
        return self.nombre

    def _get_session_auth_hash(self, secret: str | None = None) -> str:
        """Hash que Django guarda en la sesión y compara en cada petición.

        Mezcla la clave con `version_sesion`: al incrementarla se invalidan todas las sesiones
        abiertas aunque la clave no cambie. Se sobrescribe el método interno (y no
        `get_session_auth_hash`) para que también lo usen las claves secretas anteriores de
        SECRET_KEY_FALLBACKS. Al desplegar este cambio, las sesiones existentes caen una vez.
        """
        return salted_hmac(
            "apps.cuentas.models.Usuario.get_session_auth_hash",
            f"{self.password}:{self.version_sesion}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    def get_short_name(self) -> str:
        return self.nombre.split(" ")[0] if self.nombre else self.correo

    def clean(self) -> None:
        super().clean()
        if (
            not self._state.adding
            and not self.asignaciones_rol.filter(rol=self.rol, revocado_en__isnull=True).exists()
        ):
            raise ValidationError({"rol": "El rol activo debe tener una asignación vigente."})

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding or not self.rol:
            super().save(*args, **kwargs)
            return
        alias = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=alias):
            super().save(*args, **kwargs)
            AsignacionRol.objects.using(alias).create(
                usuario=self, rol=self.rol, motivo="Rol inicial de la cuenta"
            )

    @property
    def es_interno(self) -> bool:
        """Indica si el perfil activo es de gestión o de sección."""
        return self.rol in ROLES_INTERNOS

    @property
    def exige_segundo_factor(self) -> bool:
        """La cuenta usa segundo factor si cualquiera de sus roles lo exige."""
        from .roles import exige_segundo_factor

        return exige_segundo_factor(self)

    @property
    def es_trabajador(self) -> bool:
        """La cuenta usa el acceso de trabajadores."""
        return self.rol in ROLES_TRABAJADORES

    @property
    def es_cliente(self) -> bool:
        """Consumidor o cliente empresa: entra por el acceso de clientes."""
        return self.rol in ROLES_CLIENTES


class AsignacionRol(models.Model):
    """Historial de perfiles asignados a una cuenta."""

    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name="asignaciones_rol")
    rol = models.CharField(max_length=20, choices=Rol.choices)
    asignado_por = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    asignado_en = models.DateTimeField(auto_now_add=True)
    motivo = models.CharField(max_length=MAX_MOTIVO)
    revocado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["usuario", "rol"],
                condition=models.Q(revocado_en__isnull=True),
                name="asignacion_rol_vigente_unica",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.usuario_id}: {self.get_rol_display()}"


class BitacoraInmutableError(Exception):
    """La bitácora solo admite inserciones."""


class BitacoraQuerySet(models.QuerySet["Bitacora"]):
    """Consultas de la bitácora; bloquea las actualizaciones y borrados masivos."""

    def update(self, **kwargs: Any) -> int:
        raise BitacoraInmutableError("La bitácora no se modifica.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise BitacoraInmutableError("La bitácora no se borra.")


class Bitacora(models.Model):
    """Registro de acciones críticas (RNF-10). Solo se inserta; nunca se edita ni se borra."""

    usuario = models.ForeignKey(
        Usuario,
        verbose_name="responsable",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    rol = models.CharField(
        "rol en el momento de la acción", max_length=20, choices=Rol.choices, blank=True, default=""
    )
    accion = models.CharField("acción", max_length=MAX_ACCION)
    entidad = models.CharField("entidad", max_length=MAX_ENTIDAD)
    entidad_id = models.BigIntegerField("registro afectado")
    motivo = models.CharField("motivo", max_length=MAX_MOTIVO, blank=True, default="")
    creado_en = models.DateTimeField("fecha y hora", auto_now_add=True, db_index=True)

    objects = BitacoraQuerySet.as_manager()

    class Meta:
        verbose_name = "registro de bitácora"
        verbose_name_plural = "bitácora"
        ordering: ClassVar = ["-creado_en", "-id"]
        indexes: ClassVar = [models.Index(fields=["entidad", "entidad_id"])]
        permissions: ClassVar = [("ver_bitacora", "Puede ver la bitácora")]

    def __str__(self) -> str:
        return f"{self.creado_en:%Y-%m-%d %H:%M} {self.accion} {self.entidad}#{self.entidad_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk is not None:
            raise BitacoraInmutableError("La bitácora no se modifica.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise BitacoraInmutableError("La bitácora no se borra.")


class EstadoSolicitud(models.TextChoices):
    """Estado de una solicitud de cuenta mayorista (HU-70, HU-71)."""

    PENDIENTE = "pendiente", "Pendiente del dueño"
    APROBADA = "aprobada", "Aprobada"
    RECHAZADA = "rechazada", "Rechazada"
    VERIFICANDO = "verificando", "Verificando antecedentes"
    NO_ADMITIDA = "no_admitida", "No admitida"
    VERIFICACION_PENDIENTE = "verificacion_pendiente", "Verificación pendiente"


ESTADOS_EN_VERIFICACION = (
    EstadoSolicitud.VERIFICANDO,
    EstadoSolicitud.VERIFICACION_PENDIENTE,
)
ESTADOS_SOLICITUD_ABIERTA = (*ESTADOS_EN_VERIFICACION, EstadoSolicitud.PENDIENTE)


class ActividadPermitida(models.Model):
    codigo = models.CharField(max_length=6, unique=True, validators=[RegexValidator(r"^[0-9]{6}$")])
    glosa = models.CharField(max_length=200)
    activa = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.codigo} {self.glosa}"


class Region(models.TextChoices):
    """Regiones de Chile, para la dirección comercial de una solicitud mayorista."""

    ARICA = "XV", "Arica y Parinacota"
    TARAPACA = "I", "Tarapacá"
    ANTOFAGASTA = "II", "Antofagasta"
    ATACAMA = "III", "Atacama"
    COQUIMBO = "IV", "Coquimbo"
    VALPARAISO = "V", "Valparaíso"
    METROPOLITANA = "RM", "Metropolitana de Santiago"
    OHIGGINS = "VI", "Libertador General Bernardo O'Higgins"
    MAULE = "VII", "Maule"
    NUBLE = "XVI", "Ñuble"
    BIOBIO = "VIII", "Biobío"
    ARAUCANIA = "IX", "La Araucanía"
    LOS_RIOS = "XIV", "Los Ríos"
    LOS_LAGOS = "X", "Los Lagos"
    AYSEN = "XI", "Aysén del General Carlos Ibáñez del Campo"
    MAGALLANES = "XII", "Magallanes y de la Antártica Chilena"


class TipoNegocio(models.TextChoices):
    TIENDA_FISICA = "tienda_fisica", "Tienda física"
    COMERCIO_ELECTRONICO = "comercio_electronico", "Comercio electrónico"
    DISTRIBUIDOR = "distribuidor", "Distribuidor"
    OTRO = "otro", "Otro"


class SolicitudMayorista(models.Model):
    """Pedido de una cuenta de cliente para comprar al por mayor (HU-70).

    Mientras está pendiente, la cuenta sigue siendo de consumidor: no ve precios mayoristas ni
    pide en el portal. El dueño la aprueba (crea o vincula el Cliente empresa y cambia el rol) o
    la rechaza con motivo (HU-71). Nunca se borra.
    """

    usuario = models.ForeignKey(
        Usuario,
        verbose_name="cuenta",
        on_delete=models.PROTECT,
        related_name="solicitudes_mayoristas",
    )
    rut = models.CharField("RUT de la empresa", max_length=12)
    razon_social = models.CharField("razón social", max_length=150)
    giro = models.CharField("giro", max_length=150)
    tipo_negocio = models.CharField(
        max_length=20, choices=TipoNegocio.choices, blank=True, default=""
    )
    tipo_negocio_otro = models.CharField(max_length=120, blank=True, default="")
    sitio_web = models.URLField(
        blank=True, default="", validators=[URLValidator(schemes=["http", "https"])]
    )
    redes = models.CharField(max_length=200, blank=True, default="")
    direccion = models.CharField("dirección comercial", max_length=200)
    comuna = models.CharField("comuna", max_length=80)
    region = models.CharField("región", max_length=4, choices=Region.choices)
    telefono = models.CharField("teléfono", max_length=30)
    correo_facturacion = models.EmailField("correo de facturación", max_length=150)
    contacto_nombre = models.CharField("nombre del contacto", max_length=120)
    contacto_cargo = models.CharField("cargo del contacto", max_length=80)
    volumen_mensual = models.PositiveIntegerField("volumen estimado mensual (correas)")
    terminos_aceptados_en = models.DateTimeField("aceptó términos y privacidad")
    estado = models.CharField(
        "estado",
        max_length=24,
        choices=EstadoSolicitud.choices,
        default=EstadoSolicitud.PENDIENTE,
        db_index=True,
    )
    verificacion = models.JSONField(default=dict, blank=True)
    cliente = models.ForeignKey(
        "ventas.Cliente",
        verbose_name="cliente empresa",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    decidida_por = models.ForeignKey(
        Usuario,
        verbose_name="decidida por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    decidida_en = models.DateTimeField("decidida el", null=True, blank=True)
    motivo = models.CharField("motivo", max_length=MAX_MOTIVO, blank=True, default="")
    creada_en = models.DateTimeField("recibida el", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "solicitud de cuenta mayorista"
        verbose_name_plural = "solicitudes de cuentas mayoristas"
        ordering: ClassVar = ["-creada_en", "-id"]
        constraints: ClassVar = [
            # Una sola solicitud pendiente por cuenta.
            models.UniqueConstraint(
                fields=["usuario"],
                condition=models.Q(estado__in=ESTADOS_SOLICITUD_ABIERTA),
                name="una_solicitud_mayorista_pendiente",
            ),
            models.CheckConstraint(
                condition=~models.Q(estado="aprobada") | models.Q(cliente__isnull=False),
                name="solicitud_aprobada_con_cliente",
            ),
        ]

    def __str__(self) -> str:
        return f"Solicitud mayorista de {self.razon_social} ({self.get_estado_display().lower()})"


class ComentarioSolicitudMayorista(models.Model):
    solicitud = models.ForeignKey(
        SolicitudMayorista, on_delete=models.PROTECT, related_name="comentarios"
    )
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    texto = models.CharField(max_length=MAX_MOTIVO)
    clave = models.UUIDField(unique=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering: ClassVar = ["creado_en", "pk"]

    def __str__(self) -> str:
        return f"Comentario de {self.usuario_id} en solicitud {self.solicitud_id}"
