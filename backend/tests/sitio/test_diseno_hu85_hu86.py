"""HU-85 y HU-86: unificación visual de componentes, jerarquía y armonización cromática."""

from pathlib import Path

import pytest
from django.urls import reverse

from apps.cuentas.models import Rol

pytestmark = pytest.mark.django_db

RAIZ_FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src"


def test_tokens_y_hojas_de_estilo_aplican_paleta_talabarteria_y_estados():
    tokens = (RAIZ_FRONTEND / "comun" / "tokens.css").read_text(encoding="utf-8")
    estilos = (RAIZ_FRONTEND / "comun" / "estilos.css").read_text(encoding="utf-8")
    publico = (RAIZ_FRONTEND / "publico" / "publico.css").read_text(encoding="utf-8")
    analisis = (RAIZ_FRONTEND / "comun" / "analisis.css").read_text(encoding="utf-8")
    series = (RAIZ_FRONTEND / "analitica" / "series.ts").read_text(encoding="utf-8")

    # CA-86.1 y CA-86.2: superficies cálidas y bronce de talabartería con contraste AA
    assert "--mesa-ceniza: #f3efea;" in tokens
    assert "--borde: #d8cfc2;" in tokens
    assert "--publico-oro: #c8963e;" in tokens
    assert "--publico-oro-oscuro: #a87624;" in tokens
    assert "--publico-oro-texto: #7d5314;" in tokens
    assert "--publico-oro-claro: #dfb464;" in tokens
    assert "--borde: var(--publico-taupe-claro);" in publico

    # CA-86.4: cobertura explícita de pendiente_pago en ámbar
    assert ".estado-pendiente_pago" in estilos

    # CA-86.7: paleta de analítica y mapa de calor estacional cálido
    assert '"#7b4321", "#b4893a", "#24613a", "#23507a", "#9b2318"' in series
    assert ".intensidad-4 { background:#5f3218; color:#fff; }" in analisis


def test_privacidad_gestion_unifica_paneles_botones_y_no_duplica_mensajes(
    client, crear_usuario, con_totp
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    respuesta = client.get(reverse("privacidad:gestion"))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "boton boton-primario" in html
    assert "Registrar solicitud externa" in html
    assert "Publicar versión aprobada" in html
    # La plantilla no debe volver a incluir _mensajes.html encima del bloque de base.html
    plantilla = (
        Path(__file__).resolve().parents[2] / "templates" / "privacidad" / "gestion.html"
    ).read_text(encoding="utf-8")
    assert "_mensajes.html" not in plantilla


def test_centro_notificaciones_marca_pestana_activa_y_estiliza_controles(
    client, crear_usuario, con_totp
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    html_bandeja = client.get(reverse("notificaciones:centro")).content.decode()
    assert 'href="/notificaciones/" aria-current="page"' in html_bandeja
    assert 'class="centro-filtros formulario"' in html_bandeja
    assert 'class="boton boton-primario">Aplicar filtros</button>' in html_bandeja

    html_no_leidas = client.get(
        reverse("notificaciones:centro"), {"lectura": "no_leidas"}
    ).content.decode()
    assert 'href="/notificaciones/?lectura=no_leidas" aria-current="page"' in html_no_leidas

    html_config = client.get(reverse("notificaciones:configurar")).content.decode()
    assert "panel formulario centro-configuracion" in html_config
    assert "boton boton-primario" in html_config


def test_paneles_usan_estado_neutro_en_tareas_sin_pendientes(client, crear_usuario, con_totp):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)
    html = client.get(reverse("inicio")).content.decode()
    assert "Nada pendiente" in html
    assert "estado-neutro" in html


def test_calidad_y_disponibilidad_presentan_botones_primarios_e_insignias(
    client, crear_usuario, con_totp
):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    client.force_login(dueno)

    calidad = client.get(reverse("calidad_historicos")).content.decode()
    assert "boton boton-primario" in calidad
    assert "Consultar meses" in calidad
    assert "Registrar revisión" in calidad
    assert "Registrar intervalo" in calidad

    disponibilidad = client.get(reverse("disponibilidad_materiales")).content.decode()
    assert "boton boton-primario" in disponibilidad
    assert "Guardar evaluación y revisar propuestas" in disponibilidad
