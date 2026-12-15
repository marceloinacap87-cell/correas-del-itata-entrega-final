"""Catálogo: productos, variantes vendibles y precios por canal o cliente (HU-06).

Desde I6 también guarda el catálogo web (HU-61 a HU-64): categorías, fotos, modo de venta y los
colores de cuero como una lista editable.
"""

import re
import time
from datetime import date
from decimal import Decimal
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import DatabaseError, models, router
from django.utils import timezone
from django.utils.text import slugify

from apps.ventas.models import TipoCliente


class Color(models.TextChoices):
    """Colores base del caso (negro, café y miel), con el mismo código que su `ColorCuero`.

    Desde HU-64 la lista de colores vive en `ColorCuero` y se edita sin cambiar el sistema;
    estas constantes quedan para la carga del caso, la mezcla de compras y las pruebas.
    """

    NEGRO = "negro", "Negro"
    CAFE = "cafe", "Café"
    MIEL = "miel", "Miel"


class ColorCuero(models.Model):
    """Color de cuero que ofrece el taller (HU-64). No se borra: se desactiva.

    Variante y Material guardan el `codigo` del color, como antes; así los datos existentes no
    cambian y la validación del cuero contra el color de la variante sigue comparando códigos.
    """

    codigo = models.CharField(
        "código",
        max_length=20,
        unique=True,
        validators=[
            RegexValidator(
                r"^[a-z][a-z0-9_]*$",
                "Usa minúsculas sin tildes, números o guion bajo (por ejemplo, rojo_oscuro).",
            )
        ],
    )
    nombre = models.CharField("nombre", max_length=50, unique=True)
    orden = models.PositiveSmallIntegerField("orden", default=0)
    activo = models.BooleanField(
        "disponible para variantes nuevas",
        default=True,
        help_text="Un color inactivo sigue en las variantes y materiales que ya lo usan.",
    )

    class Meta:
        verbose_name = "color de cuero"
        verbose_name_plural = "colores de cuero"
        ordering: ClassVar = ["orden", "nombre"]

    def __str__(self) -> str:
        return self.nombre

    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        olvidar_colores()

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise models.ProtectedError("Los colores no se borran: se desactivan.", {self})


# Memoria del proceso: evita consultar la base en cada `get_color_display()` de un listado. No
# usa el caché compartido (Redis) a propósito: las opciones se evalúan también en los chequeos
# de `manage.py`, que no deben depender de que Redis esté arriba. Otro proceso ve un color nuevo
# a más tardar en _SEGUNDOS_EN_PROCESO.
_SEGUNDOS_EN_PROCESO = 30
_colores_en_proceso: dict[str, Any] = {"hasta": 0.0, "valor": None}


def olvidar_colores() -> None:
    """Descarta la lista de colores guardada en este proceso, para leerla de nuevo de la base."""
    _colores_en_proceso["valor"] = None


def opciones_color() -> list[tuple[str, str]]:
    """Todos los colores (activos o no) como opciones de `Variante.color` y `Material.color`.

    Incluye los inactivos porque una variante existente debe seguir siendo válida y mostrando su
    nombre, y siempre incluye los tres colores base del caso. Si la tabla aún no existe (antes de
    migrar), devuelve los colores base.
    """
    ahora = time.monotonic()
    valor = _colores_en_proceso["valor"]
    if valor is not None and ahora < _colores_en_proceso["hasta"]:
        return list(valor)
    base = dict(Color.choices)
    try:
        desde_base = [
            (codigo, nombre)
            for codigo, nombre in ColorCuero.objects.order_by("orden", "nombre").values_list(
                "codigo", "nombre"
            )
        ]
    except DatabaseError:
        return list(base.items())
    codigos = {codigo for codigo, _ in desde_base}
    valor = desde_base + [(c, n) for c, n in base.items() if c not in codigos]
    _colores_en_proceso.update(valor=valor, hasta=ahora + _SEGUNDOS_EN_PROCESO)
    return list(valor)


def nombre_color(codigo: str) -> str:
    """Nombre visible de un código de color; si no existe, el mismo código."""
    return dict(opciones_color()).get(codigo, codigo)


def validar_color(codigo: str) -> None:
    """Exige que el código sea un color registrado (activo o no)."""
    if codigo not in dict(opciones_color()):
        raise ValidationError({"color": f"«{codigo}» no es un color de cuero registrado."})


class Categoria(models.Model):
    """Categoría del catálogo web (HU-61): agrupa productos para la portada y los filtros."""

    nombre = models.CharField("nombre", max_length=60, unique=True)
    slug = models.SlugField(
        "identificador en la dirección",
        max_length=60,
        unique=True,
        help_text="Minúsculas y guiones, por ejemplo: bolsos-de-viaje.",
    )
    orden = models.PositiveSmallIntegerField("orden", default=0)
    activa = models.BooleanField("visible en el sitio", default=True)
    es_prueba = models.BooleanField("dato de prueba", default=False)

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering: ClassVar = ["orden", "nombre"]

    def __str__(self) -> str:
        return self.nombre


class ModoVenta(models.TextChoices):
    """Cómo se ofrece un producto en el sitio (HU-62)."""

    EN_LINEA = "en_linea", "Venta en línea"
    COTIZAR = "cotizar", "Cotización"


class Producto(models.Model):
    """Modelo de correa del catálogo (por ejemplo, C4-L, 4 cm lisa); se vende en variantes.

    Desde I6 también es la ficha del catálogo web: categoría, descripción, orden y modo de venta.
    Solo se vende en línea si el taller puede programarlo (`apps.catalogo.catalogo_web`).
    """

    codigo = models.CharField("código", max_length=10, unique=True)
    nombre = models.CharField("nombre", max_length=100)
    slug = models.SlugField(max_length=200, unique=True, editable=False, blank=True)
    ancho_cm = models.PositiveSmallIntegerField(
        "ancho (cm)", help_text="Ancho de la correa; 0 si el producto no es una correa."
    )
    activo = models.BooleanField("activo", default=True)
    # Catálogo web (HU-61, HU-62)
    categoria = models.ForeignKey(
        Categoria,
        verbose_name="categoría",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="productos",
    )
    descripcion = models.TextField("descripción", max_length=1000, blank=True, default="")
    publicado_web = models.BooleanField("publicado en el sitio", default=False)
    orden = models.PositiveSmallIntegerField("orden en el catálogo", default=0)
    modo_venta = models.CharField(
        "modo de venta", max_length=10, choices=ModoVenta.choices, default=ModoVenta.EN_LINEA
    )
    # Rango referencial con IVA, en pesos enteros, para los productos que se cotizan. Sin
    # ninguno de los dos, el sitio muestra "Cotización personalizada".
    precio_desde = models.PositiveIntegerField("precio desde (CLP con IVA)", null=True, blank=True)
    precio_hasta = models.PositiveIntegerField("precio hasta (CLP con IVA)", null=True, blank=True)
    es_prueba = models.BooleanField("dato de prueba", default=False)

    class Meta:
        verbose_name = "producto"
        verbose_name_plural = "productos"
        ordering: ClassVar = ["codigo"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(precio_desde__isnull=True)
                | models.Q(precio_hasta__isnull=True)
                | models.Q(precio_hasta__gte=models.F("precio_desde")),
                name="producto_rango_precio_ordenado",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} {self.nombre}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            codigo_url = self.codigo.lower()
            # Los códigos no canónicos conservan su identidad aunque slugify los iguale.
            if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", self.codigo):
                codigo_url = f"x_{self.codigo.encode().hex()}"
            base = f"{codigo_url}--{slugify(self.nombre) or 'producto'}"
            self.slug = base
            alias = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            productos = Producto.objects.using(alias)
            sufijo = 2
            # Si se reutiliza un código, la ficha anterior conserva su URL.
            while productos.filter(slug=self.slug).exists():
                self.slug = f"{base}--{sufijo}"
                sufijo += 1
        super().save(*args, **kwargs)


class FotoProducto(models.Model):
    """Foto de un producto para el sitio (HU-63), ya recodificada y sin metadatos.

    Los archivos llevan un nombre generado; el del usuario nunca se usa.
    """

    producto = models.ForeignKey(
        Producto, verbose_name="producto", on_delete=models.PROTECT, related_name="fotos"
    )
    imagen = models.FileField("imagen", max_length=200)
    miniatura = models.FileField("miniatura", max_length=200)
    ancho = models.PositiveIntegerField("ancho (px)")
    alto = models.PositiveIntegerField("alto (px)")
    texto_alternativo = models.CharField(
        "texto alternativo",
        max_length=200,
        help_text="Describe la foto para quien no puede verla, por ejemplo: cinturón café.",
    )
    orden = models.PositiveSmallIntegerField("orden", default=0)
    es_prueba = models.BooleanField("dato de prueba", default=False)
    creado_en = models.DateTimeField("subida el", default=timezone.now)

    class Meta:
        verbose_name = "foto de producto"
        verbose_name_plural = "fotos de productos"
        ordering: ClassVar = ["producto", "orden", "pk"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=~models.Q(texto_alternativo=""), name="foto_con_texto_alternativo"
            ),
        ]

    def __str__(self) -> str:
        return f"Foto de {self.producto.codigo}: {self.texto_alternativo}"


class Variante(models.Model):
    """Combinación vendible de producto, color y largo (48 en el caso)."""

    producto = models.ForeignKey(
        Producto, verbose_name="producto", on_delete=models.PROTECT, related_name="variantes"
    )
    # Código de un ColorCuero (HU-64). Sin `choices` fijas: se valida en clean() contra la tabla,
    # así los chequeos de manage.py no consultan la base.
    color = models.CharField("color", max_length=20)
    largo_cm = models.PositiveSmallIntegerField("largo (cm)")
    activa = models.BooleanField("activa", default=True)

    class Meta:
        verbose_name = "variante"
        verbose_name_plural = "variantes"
        ordering: ClassVar = ["producto__codigo", "color", "largo_cm"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["producto", "color", "largo_cm"], name="variante_unica"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.producto.codigo} {self.get_color_display()} {self.largo_cm} cm"

    def get_color_display(self) -> str:
        """Nombre visible del color (por ejemplo, "Café" para "cafe")."""
        return nombre_color(self.color)

    def clean(self) -> None:
        validar_color(self.color)


class CanalPrecio(models.TextChoices):
    """Canal al que se aplica un precio: empresas (mayorista) o consumidores (detalle)."""

    EMPRESA = "empresa", "Empresa"
    CONSUMIDOR = "consumidor", "Consumidor"


class PrecioQuerySet(models.QuerySet["PrecioCliente"]):
    """Consultas de precios; impide el borrado masivo porque los precios solo se anulan."""

    def activos(self) -> "PrecioQuerySet":
        """Precios no anulados, estén o no vigentes."""
        return self.filter(anulado_en__isnull=True)

    def delete(self) -> tuple[int, dict[str, int]]:
        raise models.ProtectedError("Los precios no se borran: se anulan.", set(self))


class PrecioCliente(models.Model):
    """Precio neto vigente desde una fecha, general por canal o especial para un cliente."""

    producto = models.ForeignKey(
        Producto, verbose_name="producto", on_delete=models.PROTECT, related_name="precios"
    )
    cliente = models.ForeignKey(
        "ventas.Cliente",
        verbose_name="cliente",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="precios_especiales",
    )
    canal = models.CharField("canal", max_length=20, choices=CanalPrecio.choices)
    precio_neto = models.DecimalField(
        "precio neto",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    vigente_desde = models.DateField("vigente desde")
    # Campos técnicos (D-16): trazabilidad, idempotencia y anulación de precios no vigentes.
    motivo = models.CharField("motivo", max_length=200, blank=True, default="")
    clave_operacion = models.UUIDField("clave de operación", unique=True, null=True, blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    creado_en = models.DateTimeField("registrado el", default=timezone.now)
    anulado_en = models.DateTimeField("anulado el", null=True, blank=True)
    anulado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="anulado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    motivo_anulacion = models.CharField(
        "motivo de anulación", max_length=200, blank=True, default=""
    )

    objects = PrecioQuerySet.as_manager()

    class Meta:
        verbose_name = "precio"
        verbose_name_plural = "precios"
        ordering: ClassVar = ["producto__codigo", "canal", "-vigente_desde"]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(precio_neto__gt=0), name="precio_mayor_que_cero"
            ),
            # Dos restricciones de unicidad parciales (solo precios no anulados): una para el
            # precio general del canal y otra para el especial de un cliente. Funcionan igual
            # en PostgreSQL y SQLite.
            models.UniqueConstraint(
                fields=["producto", "canal", "vigente_desde"],
                condition=models.Q(cliente__isnull=True, anulado_en__isnull=True),
                name="precio_general_unico_por_vigencia",
            ),
            models.UniqueConstraint(
                fields=["producto", "canal", "cliente", "vigente_desde"],
                condition=models.Q(cliente__isnull=False, anulado_en__isnull=True),
                name="precio_especial_unico_por_vigencia",
            ),
        ]

    def __str__(self) -> str:
        destino = self.cliente.codigo if self.cliente else self.get_canal_display()
        return f"{self.producto.codigo} {destino} ${self.precio_neto} desde {self.vigente_desde}"

    @property
    def anulado(self) -> bool:
        """Indica si el precio se anuló; un precio anulado nunca se aplica."""
        return self.anulado_en is not None

    def es_futuro_al(self, hoy: date) -> bool:
        """Indica si el precio aún no entra en vigencia en la fecha dada."""
        return self.vigente_desde > hoy

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise models.ProtectedError("Los precios no se borran: se anulan.", {self})

    def clean(self) -> None:
        """Exige que un precio especial sea del canal que corresponde al tipo del cliente.

        Un consumidor solo puede tener precios especiales del canal consumidor y una empresa,
        del canal empresa; así el precio especial reemplaza al general del mismo canal.
        """
        if self.cliente is None:
            return
        tipo_esperado = (
            CanalPrecio.CONSUMIDOR
            if self.cliente.tipo == TipoCliente.CONSUMIDOR
            else CanalPrecio.EMPRESA
        )
        if self.canal != tipo_esperado:
            raise ValidationError(
                {
                    "canal": f"Un precio especial para {self.cliente} debe ser del canal "
                    f"{tipo_esperado.label.lower()}."
                }
            )


# --- Materiales y listas de materiales (HU-08, HU-09)


class TipoMaterial(models.TextChoices):
    """Tipos de material del modelo de datos (Anexo H)."""

    CUERO = "cuero", "Cuero"
    HEBILLA = "hebilla", "Hebilla"
    REMACHE = "remache", "Remaches y pasadores"
    HILO = "hilo", "Hilo"
    TINTE = "tinte", "Tinte"


class Unidad(models.TextChoices):
    """Unidad de stock y de consumo de un material."""

    PIEL = "piel", "piel"
    UNIDAD = "unidad", "unidad"


class Material(models.Model):
    """Cuero, hebillas e insumos con su saldo (RN-02: disponible = físico − reservado).

    En I1 el saldo viene de la carga inicial (Tabla B.12). Desde I2 solo cambia mediante
    movimientos y reservas de inventario, en servicios con bloqueo de fila (HU-10, HU-11).
    """

    codigo = models.CharField("código", max_length=20, unique=True)
    nombre = models.CharField("nombre", max_length=100)
    tipo = models.CharField("tipo", max_length=30, choices=TipoMaterial.choices)
    color = models.CharField("color", max_length=20, blank=True, default="")  # ColorCuero
    unidad = models.CharField("unidad", max_length=10, choices=Unidad.choices)
    stock_fisico = models.DecimalField(
        "stock físico", max_digits=12, decimal_places=2, default=Decimal("0")
    )
    stock_reservado = models.DecimalField(
        "stock reservado", max_digits=12, decimal_places=2, default=Decimal("0")
    )
    # Se calcula con la proyección y el plazo del proveedor en I2 (HU-14); hasta entonces es 0.
    punto_reorden = models.DecimalField(
        "punto de reorden", max_digits=12, decimal_places=2, default=Decimal("0")
    )
    tope_mensual = models.DecimalField(
        "tope mensual del proveedor", max_digits=12, decimal_places=2, null=True, blank=True
    )  # RN-10: hebillas de fragua, 200 al mes

    class Meta:
        verbose_name = "material"
        verbose_name_plural = "materiales"
        ordering: ClassVar = ["tipo", "codigo"]
        constraints: ClassVar = [
            # Ningún saldo puede quedar negativo, aunque falle la validación del servicio.
            models.CheckConstraint(
                condition=models.Q(stock_fisico__gte=0), name="material_fisico_no_negativo"
            ),
            models.CheckConstraint(
                condition=models.Q(stock_reservado__gte=0),
                name="material_reservado_no_negativo",
            ),
            # RN-02: lo disponible (físico − reservado) nunca queda negativo.
            models.CheckConstraint(
                condition=models.Q(stock_reservado__lte=models.F("stock_fisico")),
                name="material_reservado_no_supera_fisico",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} {self.nombre}"

    def get_color_display(self) -> str:
        """Nombre visible del color del material, o vacío si no tiene."""
        return nombre_color(self.color) if self.color else ""

    def clean(self) -> None:
        if self.color:
            validar_color(self.color)

    @property
    def disponible(self) -> Decimal:
        """Saldo que se puede comprometer: físico menos reservado (RN-02)."""
        return self.stock_fisico - self.stock_reservado


class ListaMateriales(models.Model):
    """Receta versionada de una variante (HU-08). Solo una versión está activa a la vez.

    Una versión no se edita: los cambios crean una versión nueva y la anterior queda en el
    historial. Así se puede explicar con qué receta se calculó cada consumo.
    """

    variante = models.ForeignKey(
        Variante, verbose_name="variante", on_delete=models.PROTECT, related_name="listas"
    )
    version = models.PositiveIntegerField("versión")
    vigente_desde = models.DateField("vigente desde")
    activa = models.BooleanField("versión en uso", default=True)
    # Campos técnicos (D-21): motivo y autor del cambio, e idempotencia del formulario (RN-06).
    motivo = models.CharField("motivo", max_length=200, blank=True, default="")
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrada por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    creado_en = models.DateTimeField("registrada el", default=timezone.now)
    clave_operacion = models.UUIDField("clave de operación", null=True, blank=True)

    class Meta:
        verbose_name = "lista de materiales"
        verbose_name_plural = "listas de materiales"
        ordering: ClassVar = ["variante", "-version"]
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["variante", "version"], name="lista_version_unica"),
            # Una sola versión activa por variante.
            models.UniqueConstraint(
                fields=["variante"],
                condition=models.Q(activa=True),
                name="lista_una_activa_por_variante",
            ),
            # Con "aplicar a todo el color" una misma clave crea varias listas: una por variante.
            models.UniqueConstraint(
                fields=["clave_operacion", "variante"],
                condition=models.Q(clave_operacion__isnull=False),
                name="lista_clave_unica_por_variante",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.variante} v{self.version}"

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise models.ProtectedError("Las listas de materiales no se borran.", {self})


class LineaLista(models.Model):
    """Componente de una lista: cantidad por correa y holgura (RN-04 para el cuero)."""

    lista = models.ForeignKey(
        ListaMateriales, verbose_name="lista", on_delete=models.PROTECT, related_name="lineas"
    )
    material = models.ForeignKey(
        Material, verbose_name="material", on_delete=models.PROTECT, related_name="+"
    )
    # 6 decimales (el Anexo H dice 4): con 4, 1/27,2 queda en 0,0368 y el cuero de un pedido
    # grande se desvía un centésimo de piel (D-21).
    cantidad = models.DecimalField(
        "cantidad por correa",
        max_digits=12,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    holgura_pct = models.DecimalField(
        "holgura (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )

    class Meta:
        verbose_name = "línea de lista de materiales"
        verbose_name_plural = "líneas de lista de materiales"
        ordering: ClassVar = ["material__tipo", "material__codigo"]
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["lista", "material"], name="linea_lista_unica"),
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="linea_lista_cantidad_positiva"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.material.codigo}: {self.cantidad} por correa (+{self.holgura_pct} %)"

    @property
    def por_cien(self) -> Decimal:
        """Cantidad para 100 correas con la holgura incluida (para leerla sin decimales largos)."""
        return self.cantidad * (100 + self.holgura_pct)
