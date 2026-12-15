# HU-61, HU-62 y HU-63: categorías, ficha web del producto (descripción, orden, publicación,
# modo de venta y rango de precio para cotizar) y fotos.
#
# Los productos que ya existen (las correas del caso) quedan en la categoría "Correas", en modo
# en línea, y se publican solo si cumplen la regla de venta en línea a la fecha de la migración:
# variantes activas, precio vigente para consumidor, lista de materiales activa en cada variante
# activa y tiempo estándar en todas las estaciones activas. Es reversible: al revertir se quitan
# los campos, las fotos y las categorías.

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models
from django.utils import timezone


def _cumple_en_linea(apps, producto, hoy):
    Variante = apps.get_model("catalogo", "Variante")
    PrecioCliente = apps.get_model("catalogo", "PrecioCliente")
    ListaMateriales = apps.get_model("catalogo", "ListaMateriales")
    Estacion = apps.get_model("planificacion", "Estacion")
    TiempoEstandar = apps.get_model("planificacion", "TiempoEstandar")
    variantes = set(
        Variante.objects.filter(producto=producto, activa=True).values_list("pk", flat=True)
    )
    if not variantes or not producto.activo:
        return False
    if not PrecioCliente.objects.filter(
        producto=producto,
        canal="consumidor",
        cliente__isnull=True,
        anulado_en__isnull=True,
        vigente_desde__lte=hoy,
    ).exists():
        return False
    con_lista = set(
        ListaMateriales.objects.filter(
            variante_id__in=variantes, activa=True, vigente_desde__lte=hoy
        ).values_list("variante_id", flat=True)
    )
    if con_lista != variantes:
        return False
    activas = set(Estacion.objects.filter(activa=True).values_list("pk", flat=True))
    con_tiempo = set(
        TiempoEstandar.objects.filter(
            producto=producto, estacion_id__in=activas, vigente_desde__lte=hoy
        ).values_list("estacion_id", flat=True)
    )
    return bool(activas) and con_tiempo == activas


def correas_en_su_categoria(apps, schema_editor):
    Producto = apps.get_model("catalogo", "Producto")
    Categoria = apps.get_model("catalogo", "Categoria")
    productos = list(Producto.objects.all())
    if not productos:
        return
    correas, _ = Categoria.objects.get_or_create(
        slug="correas", defaults={"nombre": "Correas", "orden": 1}
    )
    hoy = timezone.localdate()
    for orden, producto in enumerate(sorted(productos, key=lambda p: p.codigo), start=1):
        producto.categoria = correas
        producto.modo_venta = "en_linea"
        producto.orden = orden
        producto.publicado_web = _cumple_en_linea(apps, producto, hoy)
        producto.save(update_fields=["categoria", "modo_venta", "orden", "publicado_web"])


class Migration(migrations.Migration):
    dependencies = [
        ("catalogo", "0007_colores_editables"),
        ("planificacion", "0003_parametrosplanificacion_corte_secado_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="Categoria",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("nombre", models.CharField(max_length=60, unique=True, verbose_name="nombre")),
                (
                    "slug",
                    models.SlugField(
                        help_text="Minúsculas y guiones, por ejemplo: bolsos-de-viaje.",
                        max_length=60,
                        unique=True,
                        verbose_name="identificador en la dirección",
                    ),
                ),
                ("orden", models.PositiveSmallIntegerField(default=0, verbose_name="orden")),
                ("activa", models.BooleanField(default=True, verbose_name="visible en el sitio")),
                ("es_prueba", models.BooleanField(default=False, verbose_name="dato de prueba")),
            ],
            options={
                "verbose_name": "categoría",
                "verbose_name_plural": "categorías",
                "ordering": ["orden", "nombre"],
            },
        ),
        migrations.AddField(
            model_name="producto",
            name="descripcion",
            field=models.TextField(
                blank=True, default="", max_length=1000, verbose_name="descripción"
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="es_prueba",
            field=models.BooleanField(default=False, verbose_name="dato de prueba"),
        ),
        migrations.AddField(
            model_name="producto",
            name="modo_venta",
            field=models.CharField(
                choices=[("en_linea", "Venta en línea"), ("cotizar", "Cotización")],
                default="en_linea",
                max_length=10,
                verbose_name="modo de venta",
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="orden",
            field=models.PositiveSmallIntegerField(default=0, verbose_name="orden en el catálogo"),
        ),
        migrations.AddField(
            model_name="producto",
            name="precio_desde",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="precio desde (CLP con IVA)"
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="precio_hasta",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="precio hasta (CLP con IVA)"
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="publicado_web",
            field=models.BooleanField(default=False, verbose_name="publicado en el sitio"),
        ),
        migrations.AlterField(
            model_name="producto",
            name="ancho_cm",
            field=models.PositiveSmallIntegerField(
                help_text="Ancho de la correa; 0 si el producto no es una correa.",
                verbose_name="ancho (cm)",
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="categoria",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="productos",
                to="catalogo.categoria",
                verbose_name="categoría",
            ),
        ),
        migrations.AddConstraint(
            model_name="producto",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("precio_desde__isnull", True),
                    ("precio_hasta__isnull", True),
                    ("precio_hasta__gte", models.F("precio_desde")),
                    _connector="OR",
                ),
                name="producto_rango_precio_ordenado",
            ),
        ),
        migrations.CreateModel(
            name="FotoProducto",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("imagen", models.FileField(max_length=200, upload_to="", verbose_name="imagen")),
                (
                    "miniatura",
                    models.FileField(max_length=200, upload_to="", verbose_name="miniatura"),
                ),
                ("ancho", models.PositiveIntegerField(verbose_name="ancho (px)")),
                ("alto", models.PositiveIntegerField(verbose_name="alto (px)")),
                (
                    "texto_alternativo",
                    models.CharField(
                        help_text="Describe la foto para quien no puede verla, por ejemplo: "
                        "cinturón café.",
                        max_length=200,
                        verbose_name="texto alternativo",
                    ),
                ),
                ("orden", models.PositiveSmallIntegerField(default=0, verbose_name="orden")),
                ("es_prueba", models.BooleanField(default=False, verbose_name="dato de prueba")),
                (
                    "creado_en",
                    models.DateTimeField(
                        default=django.utils.timezone.now, verbose_name="subida el"
                    ),
                ),
                (
                    "producto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="fotos",
                        to="catalogo.producto",
                        verbose_name="producto",
                    ),
                ),
            ],
            options={
                "verbose_name": "foto de producto",
                "verbose_name_plural": "fotos de productos",
                "ordering": ["producto", "orden", "pk"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("texto_alternativo", ""), _negated=True),
                        name="foto_con_texto_alternativo",
                    )
                ],
            },
        ),
        migrations.RunPython(correas_en_su_categoria, migrations.RunPython.noop),
    ]
