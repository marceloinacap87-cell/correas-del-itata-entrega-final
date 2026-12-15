"""HU-60: configuración del sitio, bitácora, permisos, enlaces generados y formato seguro."""

from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import RequestFactory
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.sitio.context_processors import sitio
from apps.sitio.formato import formato_simple
from apps.sitio.models import ConfiguracionSitio, HitoHistoria
from apps.sitio.publico import DatosSitio, telefono_legible
from apps.sitio.services import guardar_configuracion

from .conftest import imagen_bytes, subida

pytestmark = pytest.mark.django_db


def _formulario(configuracion: ConfiguracionSitio, **cambios: Any) -> dict[str, Any]:
    datos = {
        campo: getattr(configuracion, campo)
        for campo in (
            "whatsapp",
            "telefono",
            "correo_contacto",
            "instagram",
            "otras_redes",
            "direccion",
            "comuna",
            "region",
            "horario",
            "portada_titulo",
            "portada_lema",
            "portada_imagen_alt",
            "nosotros_titulo",
            "nosotros_texto",
            "historia_texto",
            "nosotros_imagen_alt",
            "pie_texto",
            "politica_privacidad",
            "terminos_venta",
        )
    }
    if configuracion.es_prueba:
        datos["es_prueba"] = "on"
    datos["motivo"] = "Prueba de configuración"
    datos.update(cambios)
    return {k: v for k, v in datos.items() if v is not None}


def test_administracion_edita_historia_e_hitos_con_saneamiento_y_bitacora(
    client, crear_usuario, con_totp
):
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(admin)
    configuracion = ConfiguracionSitio.vigente()
    assert (
        client.post(
            reverse("sitio:configurar"),
            _formulario(configuracion, historia_texto="Un **taller**. <script>alert(1)</script>"),
        ).status_code
        == 302
    )
    datos = {
        "anio": 2024,
        "titulo": "Apertura del taller",
        "texto": "Primera etapa. <img src=x onerror=alert(1)>",
        "orden": 1,
        "activo": "on",
        "motivo": "Registrar un hito de prueba",
    }
    assert client.post(reverse("sitio:hito_nuevo"), datos).status_code == 302
    hito = HitoHistoria.objects.get()
    publico = client.get(reverse("sitio:nosotros")).content.decode()
    assert "Nuestra historia" in publico and "<strong>taller</strong>" in publico
    assert "Apertura del taller" in publico and "2024" in publico
    assert "<script>alert(1)</script>" not in publico and "&lt;script&gt;" in publico
    assert "<img src=x onerror=alert(1)>" not in publico and "&lt;img" in publico
    assert (
        client.post(
            reverse("sitio:hito_editar", args=[hito.pk]), {**datos, "activo": ""}
        ).status_code
        == 302
    )
    assert "Apertura del taller" not in client.get(reverse("sitio:nosotros")).content.decode()
    assert HitoHistoria.objects.filter(pk=hito.pk).exists()
    assert Bitacora.objects.filter(accion="guardar_hito_historia", usuario=admin).count() == 2
    assert "Registrar un hito de prueba" in client.get(reverse("sitio:configurar")).content.decode()
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    assert client.post(reverse("sitio:hito_nuevo"), datos).status_code == 403


def test_valores_iniciales_de_prueba_del_ejemplo_del_cliente():
    configuracion = ConfiguracionSitio.vigente()
    assert configuracion.es_prueba
    assert configuracion.whatsapp == configuracion.telefono == "+56989574974"
    assert configuracion.correo_contacto == "talabarteria.chillan87@gmail.com"
    assert (configuracion.comuna, configuracion.region) == ("Chillán", "Ñuble")
    assert "Lunes a sábado: 9:00 a 15:00" in configuracion.horario
    textos = configuracion.nosotros_texto + configuracion.politica_privacidad
    assert "Jazmín" not in textos and "TJ.cl" not in textos
    assert "retracto" in configuracion.terminos_venta


@pytest.mark.parametrize("rol", ["finanzas", "operario", "cliente_empresa", "consumidor"])
def test_solo_el_dueno_configura_el_sitio(client, sin_permiso, rol):
    client.force_login(sin_permiso[rol])
    url = reverse("sitio:configurar")
    assert client.get(url).status_code == 403
    configuracion = ConfiguracionSitio.vigente()
    respuesta = client.post(url, _formulario(configuracion, whatsapp="+56911111111"))
    assert respuesta.status_code == 403
    assert ConfiguracionSitio.vigente().whatsapp == "+56989574974"
    with pytest.raises(PermissionDenied):
        guardar_configuracion(usuario=sin_permiso[rol], datos={"whatsapp": "+1"}, motivo="x")


def test_anonimo_va_al_ingreso(client):
    respuesta = client.get(reverse("sitio:configurar"))
    assert respuesta.status_code == 302
    assert "next=" in respuesta["Location"]


def test_dueno_edita_por_secciones_y_queda_en_la_bitacora(cliente_dueno, dueno):
    url = reverse("sitio:configurar")
    pagina = cliente_dueno.get(url)
    assert pagina.status_code == 200
    contenido = pagina.content.decode()
    for seccion in ("Contacto", "Redes sociales", "Ubicación y horario", "Páginas legales"):
        assert seccion in contenido
    configuracion = ConfiguracionSitio.vigente()
    respuesta = cliente_dueno.post(
        url,
        _formulario(
            configuracion,
            whatsapp="+56 9 1234-5678",
            horario="Lunes a viernes: 9:00 a 18:00\nSábado: 10:00 a 14:00",
            instagram="@otra.cuenta",
            motivo="Horario de verano",
        ),
    )
    assert respuesta.status_code == 302
    configuracion.refresh_from_db()
    assert configuracion.whatsapp == "+56912345678"
    assert configuracion.instagram == "otra.cuenta"
    assert configuracion.actualizado_por == dueno
    registro = Bitacora.objects.get(accion="configurar_sitio")
    assert registro.usuario == dueno
    assert registro.motivo.startswith("Horario de verano (cambió ")
    assert "WhatsApp" in registro.motivo and "horario de atención" in registro.motivo
    assert "teléfono" not in registro.motivo


def test_motivo_obligatorio_y_sin_cambios_no_registra(cliente_dueno, dueno):
    url = reverse("sitio:configurar")
    configuracion = ConfiguracionSitio.vigente()
    respuesta = cliente_dueno.post(url, _formulario(configuracion, motivo=""))
    assert respuesta.status_code == 400
    with pytest.raises(ValidationError):
        guardar_configuracion(usuario=dueno, datos={"whatsapp": "+56911111111"}, motivo=" ")
    respuesta = cliente_dueno.post(url, _formulario(configuracion))
    assert respuesta.status_code == 302
    assert not Bitacora.objects.filter(accion="configurar_sitio").exists()


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("whatsapp", "989574974"),
        ("telefono", "+56 9 abc"),
        ("correo_contacto", "no-es-correo"),
        ("instagram", "con espacio"),
        ("otras_redes", "Facebook | http://inseguro.cl"),
        ("otras_redes", "Facebook | javascript:alert(1)"),
    ],
)
def test_rechaza_datos_de_contacto_invalidos(cliente_dueno, campo, valor):
    configuracion = ConfiguracionSitio.vigente()
    respuesta = cliente_dueno.post(
        reverse("sitio:configurar"), _formulario(configuracion, **{campo: valor})
    )
    assert respuesta.status_code == 400
    assert getattr(ConfiguracionSitio.vigente(), campo) == getattr(configuracion, campo)


def test_sube_imagenes_y_video_de_portada_y_los_reemplaza(cliente_dueno, settings):
    url = reverse("sitio:configurar")
    configuracion = ConfiguracionSitio.vigente()
    video = subida("mi video.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 100, "video/mp4")
    respuesta = cliente_dueno.post(
        url,
        _formulario(
            configuracion,
            portada_imagen_alt="Taller de cuero",
            portada_imagen_archivo=subida("Mi Foto Personal.jpg"),
            portada_video_archivo=video,
        ),
    )
    assert respuesta.status_code == 302, respuesta.content.decode()[:500]
    configuracion.refresh_from_db()
    assert configuracion.portada_imagen.name.startswith("sitio/")
    assert configuracion.portada_imagen.name.endswith(".webp")
    assert "Personal" not in configuracion.portada_imagen.name
    assert configuracion.portada_video.name.endswith(".mp4")
    assert "mi video" not in configuracion.portada_video.name
    vista = DatosSitio(configuracion)
    assert vista.portada_imagen_url.startswith(settings.MEDIA_URL)
    assert vista.portada_video_url.endswith(".mp4")


def test_imagen_de_portada_exige_texto_alternativo(cliente_dueno):
    configuracion = ConfiguracionSitio.vigente()
    respuesta = cliente_dueno.post(
        reverse("sitio:configurar"),
        _formulario(configuracion, portada_imagen_alt="", portada_imagen_archivo=subida()),
    )
    assert respuesta.status_code == 400
    assert not ConfiguracionSitio.vigente().portada_imagen


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [("video.mp4", b"esto no es un video mp4"), ("video.mov", b"\x00\x00\x00\x18ftypqt  ")],
)
def test_rechaza_video_que_no_es_mp4(cliente_dueno, nombre, contenido):
    configuracion = ConfiguracionSitio.vigente()
    respuesta = cliente_dueno.post(
        reverse("sitio:configurar"),
        _formulario(configuracion, portada_video_archivo=subida(nombre, contenido, "video/mp4")),
    )
    assert respuesta.status_code == 400
    assert not ConfiguracionSitio.vigente().portada_video


def test_rechaza_video_demasiado_grande(dueno, settings, monkeypatch):
    monkeypatch.setattr("apps.sitio.archivos.MAX_BYTES_VIDEO", 50)
    video = subida("v.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 100, "video/mp4")
    with pytest.raises(ValidationError) as error:
        guardar_configuracion(
            usuario=dueno, datos={}, motivo="Video", archivos={"portada_video": video}
        )
    assert "portada_video" in error.value.message_dict


def test_quitar_imagen_registra_el_cambio(dueno):
    guardar_configuracion(
        usuario=dueno,
        datos={"nosotros_imagen_alt": "Manos de artesano"},
        motivo="Imagen nueva",
        archivos={"nosotros_imagen": subida(contenido=imagen_bytes("PNG"), tipo="image/png")},
    )
    assert ConfiguracionSitio.vigente().nosotros_imagen
    guardar_configuracion(usuario=dueno, datos={}, motivo="Sin imagen", quitar={"nosotros_imagen"})
    assert not ConfiguracionSitio.vigente().nosotros_imagen
    assert Bitacora.objects.filter(accion="configurar_sitio").count() == 2


def test_procesador_de_contexto_entrega_enlaces_validados(django_assert_max_num_queries):
    configuracion = ConfiguracionSitio.vigente()
    configuracion.direccion = "Av. O'Higgins 123"
    configuracion.otras_redes = "Facebook | https://www.facebook.com/talabarteria"
    configuracion.save()
    request = RequestFactory().get("/")
    with django_assert_max_num_queries(1):
        datos = sitio(request)["sitio"]
        assert datos.enlace_whatsapp == "https://wa.me/56989574974"
        assert datos.enlace_telefono == "tel:+56989574974"
        assert datos.enlace_correo == "mailto:talabarteria.chillan87@gmail.com"
        assert datos.enlace_instagram == "https://www.instagram.com/talabarteria_chillan/"
        assert datos.instagram == "@talabarteria_chillan"
        assert datos.whatsapp == "+56 9 8957 4974"
        assert datos.direccion == "Av. O'Higgins 123, Chillán, Ñuble"
        assert datos.enlace_mapa == (
            "https://www.google.com/maps/search/?api=1&query=Av.+O%27Higgins+123%2C+"
            "Chill%C3%A1n%2C+%C3%91uble%2C+Chile"
        )
        assert [r.nombre for r in datos.redes] == ["Instagram", "Facebook"]
        assert datos.horario == ["Lunes a sábado: 9:00 a 15:00"]
        assert "<h2>" in datos.terminos_venta_html
        assert datos.es_prueba


def test_enlaces_vacios_si_el_dato_no_es_valido():
    configuracion = ConfiguracionSitio.vigente()
    # Valores inválidos guardados sin pasar por el formulario no generan enlaces.
    configuracion.whatsapp = "abc"
    configuracion.telefono = ""
    configuracion.correo_contacto = "x"
    configuracion.instagram = "mal usuario"
    configuracion.direccion = configuracion.comuna = configuracion.region = ""
    configuracion.otras_redes = "sin formato"
    datos = DatosSitio(configuracion)
    assert datos.enlace_whatsapp == datos.enlace_telefono == datos.enlace_correo == ""
    assert datos.enlace_instagram == datos.enlace_mapa == datos.instagram == ""
    assert datos.redes == []


def test_telefono_legible():
    assert telefono_legible("+56989574974") == "+56 9 8957 4974"
    assert telefono_legible("+56422123456") == "+56 42 212 3456"
    assert telefono_legible("+5491112345678") == "+5491112345678"


def test_formato_simple_escapa_todo_el_html():
    texto = (
        "## Título <script>alert(1)</script>\n\n"
        "Párrafo con **negrita** y *cursiva*\nsegunda línea "
        '<a href="javascript:alert(1)">x</a>\n\n'
        "- uno\n- <img src=x onerror=alert(1)>"
    )
    html = formato_simple(texto)
    assert "<script>" not in html and "<a " not in html and "<img" not in html
    assert "&lt;script&gt;" in html
    assert "<h2>Título &lt;script&gt;" in html
    assert "<strong>negrita</strong>" in html and "<em>cursiva</em>" in html
    assert "<br>" in html
    assert "<ul><li>uno</li><li>&lt;img" in html
    assert formato_simple("") == ""
    assert formato_simple(None) == ""
