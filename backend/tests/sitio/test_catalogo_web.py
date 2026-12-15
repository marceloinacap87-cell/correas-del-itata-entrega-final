"""HU-61 y HU-62: categorías, ficha web, regla en línea o cotizar, precio a mostrar y permisos."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.catalogo import catalogo_web as servicio
from apps.catalogo.models import (
    CanalPrecio,
    Categoria,
    FotoProducto,
    ListaMateriales,
    ModoVenta,
    PrecioCliente,
    Producto,
)
from apps.catalogo.services import con_iva
from apps.cuentas.models import Bitacora
from apps.planificacion.models import Estacion

from .conftest import subida

pytestmark = pytest.mark.django_db

HOY = date(2026, 11, 11)


def test_cumple_la_regla_con_variantes_precio_lista_y_tiempos(programable):
    c4 = programable["productos"]["C4-L"]
    assert servicio.faltantes_en_linea([c4], HOY) == {c4.pk: []}
    assert servicio.cumple_en_linea(c4, HOY)


def test_falta_cada_requisito_se_informa(catalogo):
    sin_nada = Producto.objects.create(codigo="X-1", nombre="Sin nada", ancho_cm=0, activo=False)
    faltan = servicio.faltantes_en_linea([catalogo["C4-L"], sin_nada], HOY)
    assert any("lista de materiales" in f for f in faltan[catalogo["C4-L"].pk])
    assert any("tiempos estándar" in f for f in faltan[catalogo["C4-L"].pk])
    assert not any("precio" in f for f in faltan[catalogo["C4-L"].pk])
    textos = " ".join(faltan[sin_nada.pk])
    for parte in ("no está activo", "variantes activas", "precio vigente", "tiempos"):
        assert parte in textos


def test_estacion_nueva_sin_tiempo_deja_de_cumplir(programable):
    c4 = programable["productos"]["C4-L"]
    Estacion.objects.create(nombre="Embalaje", orden=3)
    assert not servicio.cumple_en_linea(c4, HOY)


def test_no_publica_en_linea_si_no_cumple_pero_si_para_cotizar(catalogo, dueno):
    c4 = catalogo["C4-L"]
    with pytest.raises(ValidationError, match="No se puede publicar para venta en línea"):
        servicio.publicar_producto(usuario=dueno, producto=c4, publicar=True, motivo="x", hoy=HOY)
    c4.refresh_from_db()
    assert not c4.publicado_web
    c4.modo_venta = ModoVenta.COTIZAR
    servicio.guardar_producto(usuario=dueno, producto=c4, motivo="Se cotiza", hoy=HOY)
    servicio.publicar_producto(usuario=dueno, producto=c4, publicar=True, motivo="Ver", hoy=HOY)
    c4.refresh_from_db()
    assert c4.publicado_web
    assert Bitacora.objects.filter(accion="publicar_producto_web", entidad_id=c4.pk).exists()


def test_publica_en_linea_y_si_deja_de_cumplir_la_tienda_no_lo_ofrece(programable, dueno):
    c4 = programable["productos"]["C4-L"]
    servicio.publicar_producto(usuario=dueno, producto=c4, publicar=True, motivo="Venta", hoy=HOY)
    assert c4.pk in servicio.productos_en_linea(HOY)
    assert servicio.variantes_en_linea(HOY).filter(producto=c4).count() == 12
    tarjeta = next(t for t in servicio.catalogo_publico(HOY) if t.producto == c4)
    assert tarjeta.en_linea
    # Se desactiva la lista de una variante: el producto deja de cumplir la regla.
    ListaMateriales.objects.filter(variante__producto=c4).update(activa=False)
    assert c4.pk not in servicio.productos_en_linea(HOY)
    assert not servicio.variantes_en_linea(HOY).filter(producto=c4).exists()
    tarjeta = next(t for t in servicio.catalogo_publico(HOY) if t.producto == c4)
    assert not tarjeta.en_linea
    assert tarjeta.precio.texto == servicio.COTIZACION_PERSONALIZADA


def test_precio_desde_con_iva_igual_al_que_cobra_la_tienda(programable, dueno):
    c4 = programable["productos"]["C4-L"]
    netos = {c4.pk: Decimal("12605.04")}
    precio = servicio.precio_a_mostrar(c4, True, netos)
    assert precio.texto == "Desde $15.000 con IVA"
    assert precio.desde == int(con_iva(Decimal("12605.04"))) == 15000
    # Un precio nuevo más bajo, vigente hoy, cambia el precio a mostrar.
    PrecioCliente.objects.create(
        producto=c4,
        canal=CanalPrecio.CONSUMIDOR,
        precio_neto=Decimal("10000"),
        vigente_desde=HOY,
    )
    servicio.publicar_producto(usuario=dueno, producto=c4, publicar=True, motivo="V", hoy=HOY)
    tarjeta = next(t for t in servicio.catalogo_publico(HOY) if t.producto == c4)
    assert tarjeta.precio.texto == "Desde $11.900 con IVA"


@pytest.mark.parametrize(
    ("desde", "hasta", "texto"),
    [
        (45000, 65000, "$45.000 a $65.000 con IVA"),
        (45000, None, "Desde $45.000 con IVA"),
        (None, 65000, "Hasta $65.000 con IVA"),
        (45000, 45000, "Desde $45.000 con IVA"),
        (None, None, "Cotización personalizada"),
    ],
)
def test_precio_a_mostrar_para_cotizar(desde, hasta, texto):
    producto = Producto(
        pk=99, codigo="M", nombre="M", ancho_cm=0, precio_desde=desde, precio_hasta=hasta
    )
    assert servicio.precio_a_mostrar(producto, False, {99: Decimal(1)}).texto == texto


def test_rango_invertido_se_rechaza(catalogo, dueno):
    c4 = catalogo["C4-L"]
    c4.modo_venta, c4.precio_desde, c4.precio_hasta = ModoVenta.COTIZAR, 10, 5
    with pytest.raises(ValidationError):
        servicio.guardar_producto(usuario=dueno, producto=c4, motivo="x", hoy=HOY)


def test_catalogo_publico_ordena_y_oculta_categorias_y_productos(catalogo, dueno):
    bolsos = Categoria.objects.create(nombre="Bolsos", slug="bolsos", orden=2)
    ocultas = Categoria.objects.create(nombre="Ocultas", slug="ocultas", orden=3, activa=False)
    for codigo, categoria, orden in (("B-2", bolsos, 2), ("B-1", bolsos, 1), ("O-1", ocultas, 1)):
        Producto.objects.create(
            codigo=codigo,
            nombre=codigo,
            ancho_cm=0,
            categoria=categoria,
            orden=orden,
            modo_venta=ModoVenta.COTIZAR,
            publicado_web=True,
        )
    Producto.objects.create(codigo="B-3", nombre="Oculto", ancho_cm=0, categoria=bolsos)
    codigos = [t.producto.codigo for t in servicio.catalogo_publico(HOY)]
    assert codigos == ["B-1", "B-2"]
    assert [t.producto.codigo for t in servicio.catalogo_publico(HOY, bolsos)] == ["B-1", "B-2"]
    assert servicio.categorias_publicas() == [bolsos]


@pytest.mark.parametrize("rol", ["administracion", "operario", "cliente_empresa", "consumidor"])
def test_solo_el_dueno_administra_el_catalogo_web(client, sin_permiso, catalogo, rol):
    usuario = sin_permiso[rol]
    client.force_login(usuario)
    c4 = catalogo["C4-L"]
    for url in (
        reverse("catalogo_web:lista"),
        reverse("catalogo_web:producto", args=[c4.pk]),
        reverse("catalogo_web:categorias"),
        reverse("catalogo_web:colores"),
    ):
        assert client.get(url).status_code == 403
    publicar = reverse("catalogo_web:publicar", args=[c4.pk])
    assert client.post(publicar, {"publicar": "1", "motivo": "x"}).status_code == 403
    with pytest.raises(PermissionDenied):
        servicio.guardar_categoria(
            usuario=usuario, categoria=Categoria(nombre="X", slug="x"), motivo="x"
        )
    with pytest.raises(PermissionDenied):
        servicio.subir_foto(
            usuario=usuario, producto=c4, archivo=subida(), texto_alternativo="x", motivo="x"
        )


def test_anonimo_no_entra_al_catalogo_web(client):
    assert client.get(reverse("catalogo_web:lista")).status_code == 302


def test_dueno_crea_categoria_y_producto_para_cotizar(cliente_dueno, catalogo):
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:categorias"),
        {"nombre": "Monturas", "slug": "monturas", "orden": 2, "activa": "on", "motivo": "Nueva"},
    )
    assert respuesta.status_code == 302
    monturas = Categoria.objects.get(slug="monturas")
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:producto_nuevo"),
        {
            "codigo": "MON-1",
            "nombre": "Montura de autor",
            "categoria": monturas.pk,
            "descripcion": "Hecha a mano.",
            "ancho_cm": 0,
            "orden": 1,
            "modo_venta": ModoVenta.COTIZAR,
            "precio_desde": 450000,
            "precio_hasta": 650000,
            "publicado_web": "on",
            "activo": "on",
            "motivo": "Producto nuevo",
        },
    )
    assert respuesta.status_code == 302
    montura = Producto.objects.get(codigo="MON-1")
    assert montura.publicado_web and montura.categoria == monturas
    assert Bitacora.objects.filter(accion="guardar_producto_web", entidad_id=montura.pk).exists()
    assert Bitacora.objects.filter(accion="guardar_categoria_web").exists()
    pagina = cliente_dueno.get(reverse("catalogo_web:lista")).content.decode()
    assert "$450.000 a $650.000 con IVA" in pagina
    ficha = cliente_dueno.get(reverse("catalogo_web:producto", args=[montura.pk]))
    assert ficha.status_code == 200


def test_producto_nuevo_en_linea_publicado_se_rechaza(cliente_dueno):
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:producto_nuevo"),
        {
            "codigo": "C5-L",
            "nombre": "5 cm lisa",
            "ancho_cm": 5,
            "orden": 1,
            "modo_venta": ModoVenta.EN_LINEA,
            "publicado_web": "on",
            "activo": "on",
            "motivo": "Nuevo",
        },
    )
    assert respuesta.status_code == 400
    assert not Producto.objects.filter(codigo="C5-L").exists()


def test_ficha_muestra_lo_que_falta_y_el_codigo_no_cambia(cliente_dueno, catalogo):
    c4 = catalogo["C4-L"]
    pagina = cliente_dueno.get(reverse("catalogo_web:producto", args=[c4.pk])).content.decode()
    assert "Todavía no se puede vender en línea" in pagina
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:producto", args=[c4.pk]),
        {
            "codigo": "OTRO",
            "nombre": "4 cm lisa nueva",
            "ancho_cm": 4,
            "orden": 3,
            "modo_venta": ModoVenta.EN_LINEA,
            "activo": "on",
            "motivo": "Nombre",
        },
    )
    assert respuesta.status_code == 302
    c4.refresh_from_db()
    assert (c4.codigo, c4.nombre, c4.orden) == ("C4-L", "4 cm lisa nueva", 3)
    registro = Bitacora.objects.get(accion="guardar_producto_web")
    assert "nombre" in registro.motivo and "orden en el catálogo" in registro.motivo


def test_publicar_desde_la_lista(cliente_dueno, programable):
    c4 = programable["productos"]["C4-L"]
    url = reverse("catalogo_web:publicar", args=[c4.pk])
    respuesta = cliente_dueno.post(url, {"publicar": "1", "motivo": "Venta", "volver": "lista"})
    assert respuesta["Location"] == reverse("catalogo_web:lista")
    c4.refresh_from_db()
    assert c4.publicado_web
    cliente_dueno.post(url, {"publicar": "0", "motivo": "Pausa"})
    c4.refresh_from_db()
    assert not c4.publicado_web
    assert Bitacora.objects.filter(accion="ocultar_producto_web").exists()


def test_fotos_del_producto_con_texto_alternativo(cliente_dueno, dueno, catalogo):
    c4 = catalogo["C4-L"]
    url = reverse("catalogo_web:subir_foto", args=[c4.pk])
    sin_texto = cliente_dueno.post(url, {"imagen": subida(), "motivo": "Foto"})
    assert sin_texto.status_code == 302
    assert not FotoProducto.objects.exists()
    cliente_dueno.post(url, {"imagen": subida(), "texto_alternativo": "Correa", "motivo": "F"})
    cliente_dueno.post(url, {"imagen": subida(), "texto_alternativo": "Hebilla", "motivo": "F"})
    falsa = subida("x.jpg", b"no es imagen")
    cliente_dueno.post(url, {"imagen": falsa, "texto_alternativo": "Mala", "motivo": "F"})
    fotos = list(c4.fotos.order_by("orden"))
    assert [f.texto_alternativo for f in fotos] == ["Correa", "Hebilla"]
    assert [f.orden for f in fotos] == [1, 2]
    pagina = cliente_dueno.get(reverse("catalogo_web:producto", args=[c4.pk])).content.decode()
    assert 'alt="Correa"' in pagina
    editar = reverse("catalogo_web:foto", args=[fotos[1].pk])
    cliente_dueno.post(
        editar,
        {
            "accion": "editar",
            f"foto{fotos[1].pk}-texto_alternativo": "Hebilla de fragua",
            f"foto{fotos[1].pk}-orden": 0,
            f"foto{fotos[1].pk}-motivo": "Portada",
        },
    )
    tarjeta_foto = servicio.TarjetaProducto(c4, None, False, servicio.PrecioMostrado("x"))
    assert tarjeta_foto.foto is None
    assert c4.fotos.order_by("orden").first().texto_alternativo == "Hebilla de fragua"
    rutas = (fotos[0].imagen.name, fotos[0].miniatura.name)
    with pytest.raises(ValidationError):
        servicio.quitar_foto(usuario=dueno, foto=fotos[0], motivo="")
    cliente_dueno.post(
        reverse("catalogo_web:foto", args=[fotos[0].pk]), {"accion": "quitar", "motivo": "Fea"}
    )
    assert c4.fotos.count() == 1
    assert all(r for r in rutas)
    acciones = set(Bitacora.objects.values_list("accion", flat=True))
    assert {"subir_foto_producto", "editar_foto_producto", "quitar_foto_producto"} <= acciones


def test_maximo_de_fotos(dueno, catalogo, monkeypatch):
    monkeypatch.setattr(servicio, "MAX_FOTOS", 1)
    c4: Any = catalogo["C4-L"]
    servicio.subir_foto(
        usuario=dueno, producto=c4, archivo=subida(), texto_alternativo="a", motivo="m"
    )
    with pytest.raises(ValidationError, match="como máximo"):
        servicio.subir_foto(
            usuario=dueno, producto=c4, archivo=subida(), texto_alternativo="b", motivo="m"
        )
