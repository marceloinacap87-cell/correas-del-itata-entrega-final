import pytest
from django.test import Client
from django.urls import reverse

from apps.cuentas.models import Bitacora, Rol
from apps.sitio.models import ConsultaSinRespuesta, PreguntaFrecuente

pytestmark = pytest.mark.django_db


def test_consulta_publica_usa_post_y_no_guarda_el_texto():
    cliente = Client(enforce_csrf_checks=True)
    ruta = reverse("sitio:buscar_preguntas")
    html = cliente.get(reverse("inicio")).content.decode()
    assert "¿Hacen correas a medida?" in html
    assert "data-preguntas-formulario hidden" in html
    token = cliente.cookies["csrftoken"].value
    assert cliente.get(ruta).status_code == 405
    assert cliente.post(ruta, {"consulta": "mayoreo"}).status_code == 403
    respuesta = cliente.post(ruta, {"consulta": "¿Hay MAYORÉO?", "csrfmiddlewaretoken": token})
    assert respuesta.status_code == 200
    coincidencias = respuesta.json()["respuestas"]
    assert coincidencias[0]["url"] == reverse("solicitud_mayorista")
    assert not ConsultaSinRespuesta.objects.exists()

    for consulta in ("Mi correo prueba-personal@example.test", "Consulta desconocida xyz"):
        sin_respuesta = cliente.post(ruta, {"consulta": consulta, "csrfmiddlewaretoken": token})
        assert sin_respuesta.json() == {"respuestas": []}
        assert consulta not in sin_respuesta.content.decode()
    assert ConsultaSinRespuesta.objects.get().cantidad == 2


def test_limite_de_consultas_y_longitud(client, settings):
    settings.RATELIMIT_ENABLE = True
    settings.PREGUNTAS_TASA = "2/m"
    ruta = reverse("sitio:buscar_preguntas")
    assert client.post(ruta, {"consulta": "x" * 201}).status_code == 400
    assert client.post(ruta, {"consulta": "mayorista"}).status_code == 200
    assert client.post(ruta, {"consulta": "mayorista"}).status_code == 429


def test_administracion_configura_umbrales_opciones_y_baja_logica(client, crear_usuario, con_totp):
    ruta = reverse("sitio:preguntas")
    datos = {
        "pregunta": "¿Puedo visitar la sala de ventas?",
        "respuesta": "Confirma el horario desde Contacto.",
        "palabras_clave": "showroom",
        "destino": "contacto",
        "orden": 0,
        "activa": "on",
    }
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    assert client.post(ruta, datos).status_code == 403
    admin = con_totp(crear_usuario(rol=Rol.ADMINISTRACION))
    client.force_login(admin)
    assert client.post(ruta, datos).status_code == 302
    pregunta = PreguntaFrecuente.objects.get(pregunta=datos["pregunta"])
    buscar = reverse("sitio:buscar_preguntas")
    assert client.post(buscar, {"consulta": "showroom"}).json()["respuestas"]
    assert client.post(ruta, {"accion": "umbral", "preguntas_umbral": 10}).status_code == 302
    assert not client.post(buscar, {"consulta": "showroom"}).json()["respuestas"]
    editar = reverse("sitio:pregunta_editar", args=[pregunta.pk])
    assert client.post(editar, {**datos, "activa": ""}).status_code == 302
    pregunta.refresh_from_db()
    assert not pregunta.activa
    assert Bitacora.objects.filter(usuario=admin, accion="guardar_pregunta_frecuente").count() == 2
    client.logout()
    assert pregunta.pregunta not in client.get(reverse("inicio")).content.decode()
