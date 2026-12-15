"""Catálogo de prueba para revisar el sitio antes de publicar los productos reales (HU-79).

Toma las categorías, productos, rangos de precio y fotos del diseño que entregó el cliente. Las
correas reales del caso quedan en la categoría "Correas", en venta en línea si cumplen la regla
de HU-62; el resto (monturas, bolsos, accesorios, ecuestre, viaje, mascotas y decoración) se
crea para cotizar. Todo lo creado queda marcado como dato de prueba (`es_prueba`), y las fotos
pasan por el mismo servicio de subida que usa el dueño (validación, recodificación y miniatura).

Es idempotente: repetirlo no duplica nada. Con `--retirar` oculta y desactiva los productos y
categorías de prueba, quita sus fotos y los archivos de prueba de la portada, sin tocar los
productos ni la configuración reales. Igual que cargar_caso, solo corre con DEBUG o --forzar.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalogo.catalogo_web import CARPETA_FOTOS, cumple_en_linea
from apps.catalogo.models import Categoria, FotoProducto, ModoVenta, Producto
from apps.cuentas.services import registrar
from apps.sitio.archivos import borrar_archivos, guardar_video, procesar_imagen
from apps.sitio.models import ConfiguracionSitio

DEMO = Path(__file__).resolve().parents[2] / "demo"
CARPETA_DEMO = "sitio/demo"
PREFIJO_FOTOS_DEMO = f"{CARPETA_FOTOS}/demo"

# (slug, nombre, orden)
CATEGORIAS = [
    ("monturas", "Monturas", 2),
    ("bolsos", "Bolsos", 3),
    ("accesorios", "Accesorios", 4),
    ("ecuestre", "Ecuestre", 5),
    ("viaje", "Viaje", 6),
    ("mascotas", "Mascotas", 7),
    ("decoracion", "Decoración", 8),
]


@dataclass(frozen=True)
class ProductoDemo:
    codigo: str
    nombre: str
    categoria: str
    descripcion: str
    desde: int | None
    hasta: int | None
    foto: str
    alternativo: str


# Rangos de precio del diseño del cliente, en pesos con IVA.
PRODUCTOS = [
    ProductoDemo(
        "DEMO-MON",
        "Monturas de autor",
        "monturas",
        "Monturas hechas a mano, con cuero firme y terminaciones pensadas para el uso diario.",
        450_000,
        650_000,
        "montura.jpg",
        "Montura de cuero café con costuras a la vista",
    ),
    ProductoDemo(
        "DEMO-BOL",
        "Carteras y bolsos",
        "bolsos",
        "Carteras y bolsos de cuero para el día a día, cómodos y resistentes.",
        35_000,
        95_000,
        "bolsos.jpg",
        "Bolsos de cuero en tonos café",
    ),
    ProductoDemo(
        "DEMO-MAL",
        "Maletines ejecutivos",
        "bolsos",
        "Maletines de cuero para documentos y computador, con divisiones interiores.",
        120_000,
        180_000,
        "maletin.jpg",
        "Maletín de cuero café con asa y correa",
    ),
    ProductoDemo(
        "DEMO-ACC",
        "Accesorios personalizados",
        "accesorios",
        "Fundas, cartucheras y mochilas con terminaciones a la medida de cada necesidad.",
        25_000,
        85_000,
        "mochila.png",
        "Mochila de cuero café",
    ),
    ProductoDemo(
        "DEMO-MED",
        "Creaciones a medida",
        "accesorios",
        "Piezas únicas diseñadas contigo: cuéntanos qué necesitas y lo cotizamos.",
        None,
        None,
        "funda.jpg",
        "Funda de cuero hecha a medida",
    ),
    ProductoDemo(
        "DEMO-RIE",
        "Riendas y fustas",
        "ecuestre",
        "Riendas y fustas de cuero con buen agarre, hechas para el trabajo y la competencia.",
        75_000,
        120_000,
        "riendas.jpg",
        "Caballo ensillado con riendas de cuero",
    ),
    ProductoDemo(
        "DEMO-BIL",
        "Billeteras",
        "accesorios",
        "Billeteras compactas de cuero, con espacio para tarjetas y billetes.",
        30_000,
        50_000,
        "billetera.jpg",
        "Billetera de cuero café abierta",
    ),
    ProductoDemo(
        "DEMO-LLA",
        "Llaveros y organizadores",
        "accesorios",
        "Llaveros y organizadores pequeños de cuero, durables y prácticos.",
        15_000,
        30_000,
        "llaveros.png",
        "Llaveros de cuero de distintos colores",
    ),
    ProductoDemo(
        "DEMO-ARN",
        "Arneses para mascotas",
        "mascotas",
        "Arneses y collares de cuero suave y resistente, hechos a la medida de tu mascota.",
        40_000,
        70_000,
        "arneses.jpg",
        "Arnés de cuero para perro",
    ),
    ProductoDemo(
        "DEMO-VIA",
        "Bolsos de viaje",
        "viaje",
        "Bolsos de viaje amplios y resistentes, con correa para el hombro.",
        150_000,
        250_000,
        "maleta.jpg",
        "Bolso de viaje de cuero café",
    ),
    ProductoDemo(
        "DEMO-MAR",
        "Marcos decorativos",
        "decoracion",
        "Marcos de fotos forrados en cuero, con un toque rústico para cualquier espacio.",
        20_000,
        40_000,
        "marcos.jpg",
        "Marcos de fotos forrados en cuero",
    ),
]
FOTO_CORREAS = ("correa.jpg", "Correa de cuero café con hebilla metálica")
FOTOS_CORREAS: dict[str, tuple[str, str]] = {
    "C3-L": ("correa_c3_l.jpg", "Correa de cuero café de 3 cm lisa con hebilla plateada"),
    "C4-L": ("correa_c4_l.jpg", "Correa de cuero café de 4 cm lisa con hebilla plateada"),
    "C4-D": (
        "correa_c4_d.jpg",
        "Correa de cuero café de 4 cm con doble costura y hebilla plateada",
    ),
    "C4-F": ("correa_c4_f.jpg", "Correa de cuero café de 4 cm con hebilla de fragua"),
}
NOSOTROS_IMAGEN = ("nosotros.png", "Manos de artesano trabajando una pieza de cuero")
PORTADA_VIDEO = "portada.mp4"


class Command(BaseCommand):
    """`manage.py cargar_catalogo_demo [--retirar] [--forzar]`."""

    help = "Carga (o retira con --retirar) el catálogo de prueba del sitio público."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--retirar",
            action="store_true",
            help="Oculta y desactiva lo de prueba y quita sus fotos, sin tocar datos reales.",
        )
        parser.add_argument(
            "--forzar",
            action="store_true",
            help="Permite ejecutarlo con DEBUG desactivado (preproducción o pruebas).",
        )

    def handle(self, *args: Any, **opciones: Any) -> None:
        if not settings.DEBUG and not opciones["forzar"]:
            raise CommandError(
                "cargar_catalogo_demo crea datos de prueba; solo se ejecuta con DEBUG activo "
                "o con --forzar."
            )
        resumen = self._retirar() if opciones["retirar"] else self._cargar()
        self.stdout.write(self.style.SUCCESS(resumen))

    # --- Carga

    def _foto(self, producto: Producto, nombre: str, alternativo: str) -> bool:
        existente = producto.fotos.filter(es_prueba=True).first()
        if existente is not None:
            if alternativo == FOTO_CORREAS[1] or existente.texto_alternativo != FOTO_CORREAS[1]:
                return False
            rutas_anteriores = [existente.imagen.name, existente.miniatura.name]
            with (DEMO / nombre).open("rb") as origen:
                procesada = procesar_imagen(File(origen, name=nombre), PREFIJO_FOTOS_DEMO)
            existente.imagen = procesada.imagen
            existente.miniatura = procesada.miniatura
            existente.ancho = procesada.ancho
            existente.alto = procesada.alto
            existente.texto_alternativo = alternativo
            existente.save(
                update_fields=["imagen", "miniatura", "ancho", "alto", "texto_alternativo"]
            )
            transaction.on_commit(lambda: borrar_archivos(rutas_anteriores))
            return True
        with (DEMO / nombre).open("rb") as origen:
            procesada = procesar_imagen(File(origen, name=nombre), PREFIJO_FOTOS_DEMO)
        FotoProducto.objects.create(
            producto=producto,
            imagen=procesada.imagen,
            miniatura=procesada.miniatura,
            ancho=procesada.ancho,
            alto=procesada.alto,
            texto_alternativo=alternativo,
            orden=99,
            es_prueba=True,
        )
        return True

    def _cargar(self) -> str:
        hoy = timezone.localdate()
        fotos = 0
        with transaction.atomic():
            correas, _ = Categoria.objects.get_or_create(
                slug="correas", defaults={"nombre": "Correas", "orden": 1}
            )
            categorias: dict[str, Categoria] = {}
            for slug, nombre, orden in CATEGORIAS:
                categoria, creada = Categoria.objects.get_or_create(
                    slug=slug,
                    defaults={"nombre": nombre, "orden": orden, "es_prueba": True},
                )
                if categoria.es_prueba and not categoria.activa:
                    categoria.activa = True
                    categoria.save(update_fields=["activa"])
                categorias[slug] = categoria

            # Correas reales del caso: sin categoría quedan en "Correas" y en línea si cumplen.
            reales = Producto.objects.filter(es_prueba=False, activo=True).filter(
                Q(categoria__isnull=True) | Q(categoria=correas)
            )
            publicadas = 0
            for orden, producto in enumerate(reales.order_by("codigo"), start=1):
                if producto.categoria_id is None:
                    producto.categoria = correas
                    producto.modo_venta = ModoVenta.EN_LINEA
                    producto.orden = orden
                    producto.publicado_web = cumple_en_linea(producto, hoy)
                    producto.save(
                        update_fields=["categoria", "modo_venta", "orden", "publicado_web"]
                    )
                publicadas += int(producto.publicado_web)
                fotos += self._foto(producto, *FOTOS_CORREAS.get(producto.codigo, FOTO_CORREAS))

            # En la demo local preparar_demo marca las correas como prueba; actualiza sus fotos.
            for producto in Producto.objects.filter(
                codigo__in=FOTOS_CORREAS, activo=True, es_prueba=True
            ).order_by("codigo"):
                fotos += self._foto(producto, *FOTOS_CORREAS[producto.codigo])

            for orden, datos in enumerate(PRODUCTOS, start=1):
                producto, _ = Producto.objects.update_or_create(
                    codigo=datos.codigo,
                    defaults={
                        "nombre": datos.nombre,
                        "ancho_cm": 0,
                        "activo": True,
                        "categoria": categorias[datos.categoria],
                        "descripcion": datos.descripcion,
                        "orden": orden,
                        "modo_venta": ModoVenta.COTIZAR,
                        "precio_desde": datos.desde,
                        "precio_hasta": datos.hasta,
                        "publicado_web": True,
                        "es_prueba": True,
                    },
                )
                fotos += self._foto(producto, datos.foto, datos.alternativo)

            portada = self._portada()
            registrar(
                None,
                "cargar_catalogo_demo",
                ConfiguracionSitio.vigente(),
                f"Catálogo de prueba: {len(PRODUCTOS)} productos para cotizar, {publicadas} "
                f"correas en línea, {fotos} fotos nuevas{portada}.",
            )
        return (
            f"Catálogo de prueba cargado: {len(CATEGORIAS)} categorías de prueba, "
            f"{len(PRODUCTOS)} productos para cotizar, {publicadas} correas publicadas en línea "
            f"y {fotos} fotos nuevas{portada}."
        )

    def _portada(self) -> str:
        """Video de portada e imagen de Nosotros de prueba, solo si la configuración sigue marcada
        como de prueba. La portada de prueba no lleva imagen: la entrada es el logo y el video."""
        configuracion = ConfiguracionSitio.objects.select_for_update().get(
            pk=ConfiguracionSitio.vigente().pk
        )
        if not configuracion.es_prueba:
            return "; la configuración del sitio es real y no se tocó"
        cambios = []
        # Una imagen de portada que dejó una carga de prueba anterior se quita; la que subió el
        # dueño desde la administración no está en la carpeta de prueba y se conserva.
        anterior = configuracion.portada_imagen.name
        if anterior and anterior.startswith(f"{CARPETA_DEMO}/"):
            configuracion.portada_imagen = ""
            configuracion.portada_imagen_alt = ""
            transaction.on_commit(lambda: borrar_archivos([anterior]))
            cambios.append("portada_imagen")
        archivo, alternativo = NOSOTROS_IMAGEN
        if not configuracion.nosotros_imagen.name:
            with (DEMO / archivo).open("rb") as origen:
                configuracion.nosotros_imagen = procesar_imagen(
                    File(origen, name=archivo), CARPETA_DEMO, con_miniatura=False
                ).imagen
            configuracion.nosotros_imagen_alt = alternativo
            cambios.append("nosotros_imagen")
        if not configuracion.portada_video.name:
            with (DEMO / PORTADA_VIDEO).open("rb") as origen:
                configuracion.portada_video = guardar_video(
                    File(origen, name=PORTADA_VIDEO), CARPETA_DEMO
                )
            cambios.append("portada_video")
        if cambios:
            configuracion.save()
        return "; video de portada e imagen de Nosotros de prueba" if cambios else ""

    # --- Retiro

    def _retirar(self) -> str:
        rutas: list[str | None] = []
        with transaction.atomic():
            fotos = list(FotoProducto.objects.select_for_update().filter(es_prueba=True))
            for foto in fotos:
                rutas += [foto.imagen.name, foto.miniatura.name]
                foto.delete()
            productos = Producto.objects.filter(es_prueba=True).update(
                publicado_web=False, activo=False
            )
            categorias = Categoria.objects.filter(es_prueba=True).update(activa=False)
            configuracion = ConfiguracionSitio.objects.select_for_update().get(
                pk=ConfiguracionSitio.vigente().pk
            )
            quitados = []
            for campo in ("portada_imagen", "nosotros_imagen", "portada_video"):
                archivo = getattr(configuracion, campo)
                if archivo.name and archivo.name.startswith(f"{CARPETA_DEMO}/"):
                    rutas.append(archivo.name)
                    setattr(configuracion, campo, "")
                    if campo != "portada_video":
                        setattr(configuracion, f"{campo}_alt", "")
                    quitados.append(campo)
            if quitados:
                configuracion.save()
            registrar(
                None,
                "retirar_catalogo_demo",
                configuracion,
                f"Retiro del catálogo de prueba: {productos} productos, {categorias} categorías "
                f"y {len(fotos)} fotos.",
            )
            transaction.on_commit(lambda: borrar_archivos(rutas))
        return (
            f"Catálogo de prueba retirado: {productos} productos ocultos y desactivados, "
            f"{categorias} categorías ocultas y {len(fotos)} fotos quitadas."
        )
