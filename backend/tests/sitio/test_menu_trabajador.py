"""HU-78: menú de trabajadores agrupado por área; cada rol ve solo sus áreas y enlaces."""

import re
from typing import Any

import pytest
from django.test import RequestFactory
from django.urls import resolve, reverse

from apps.cuentas.models import Rol
from apps.sitio.menu import menu_trabajador

pytestmark = pytest.mark.django_db

SOLO_DUENO = [
    "catalogo_web:lista",
    "solicitudes_mayoristas",
    "planificacion:configurar",
    "tablero",
    "analisis",
    "calidad_historicos",
    "comparacion",
    "bitacora",
]


def _menu(usuario: Any, ruta: str = "/") -> dict[str, list[str]]:
    request = RequestFactory().get(ruta)
    request.user = usuario
    request.resolver_match = resolve(ruta)
    return {g.nombre: [e.url for e in g.enlaces] for g in menu_trabajador(request)}


def _urls(menu: dict[str, list[str]]) -> set[str]:
    return {url for urls in menu.values() for url in urls}


def test_dueno_ve_las_entradas_de_ca_91_1_y_graficos(crear_usuario):
    """CA-91.1 más «Gráficos» (D-73); ni Trabajos ni Planificación."""
    menu = _menu(crear_usuario(rol=Rol.DUENO))
    assert menu == {
        "Panel del dueño": [
            reverse("inicio"),
            reverse("decisiones"),
            reverse("bi:panel"),
            reverse("bitacora"),
            reverse("analisis"),
            reverse("usuarios:lista"),
        ],
    }


def test_encabezado_del_dueno_muestra_cinco_entradas(client, crear_usuario, con_totp):
    """CA-91.1 en la plantilla: sin enlaces fijos de Trabajos; el pronóstico queda en el panel."""
    import re

    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    respuesta = client.get(reverse("inicio"))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    nav = html.split('aria-label="Áreas de trabajo"', 1)[1].split("</nav>", 1)[0]
    textos = re.findall(r'class="enlace-menu"[^>]*>([^<]+)<', nav)
    assert textos == ["Panel", "Decisiones", "BI", "Bitácora", "Gráficos", "Usuarios"]
    assert reverse("flujo:trabajos") not in nav
    assert reverse("motor_predictivo") not in nav
    assert reverse("motor_predictivo") in html  # enlace desde el panel del dueño
    assert reverse("bi:panel") in html.split("</nav>", 1)[1]  # botón «Abrir BI»
    enlace_analisis = f'href="{reverse("analisis")}"'
    assert enlace_analisis in html.split("</nav>", 1)[1]  # gráficos del análisis visual
    assert client.get(reverse("motor_predictivo")).status_code == 200
    assert client.get(reverse("analisis")).status_code == 200
    assert enlace_analisis in client.get(reverse("bi:panel")).content.decode()


def test_bi_no_enlaza_el_analisis_a_quien_no_puede_abrirlo(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    respuesta = client.get(reverse("bi:panel"))
    assert respuesta.status_code == 200
    assert f'href="{reverse("analisis")}"' not in respuesta.content.decode()


def test_trabajos_sigue_en_el_encabezado_de_otros_roles(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.JEFE_COMERCIAL))
    html = client.get(reverse("flujo:trabajos")).content.decode()
    nav = html.split('aria-label="Áreas de trabajo"', 1)[1].split("</nav>", 1)[0]
    assert reverse("flujo:trabajos") in nav
    assert reverse("motor_predictivo") in nav


def test_administracion_no_ve_lo_que_es_solo_del_dueno(crear_usuario):
    menu = _menu(crear_usuario(rol=Rol.ADMINISTRACION))
    urls = _urls(menu)
    for nombre in SOLO_DUENO:
        assert reverse(nombre) not in urls, nombre
    assert "Indicadores" not in menu
    assert reverse("ventas:bandeja") not in urls and reverse("inventario") not in urls
    assert menu["Configuración"] == [
        reverse(nombre)
        for nombre in (
            "privacidad:gestion",
            "usuarios:lista",
            "sitio:configurar",
            "cargas:inicio",
            "sitio:preguntas",
        )
    ]


def test_operario_ve_solo_el_taller(crear_usuario):
    menu = _menu(crear_usuario(rol=Rol.OPERARIO))
    assert menu == {"Producción": [reverse("produccion:escanear")]}


@pytest.mark.parametrize("rol", [Rol.CONSUMIDOR, Rol.CLIENTE_EMPRESA])
def test_clientes_no_tienen_menu_de_trabajo(crear_usuario, rol):
    assert _menu(crear_usuario(rol=rol)) == {}


def test_visitante_no_tiene_menu_de_trabajo():
    from django.contrib.auth.models import AnonymousUser

    assert _menu(AnonymousUser()) == {}


def test_marca_el_area_y_el_enlace_actual(crear_usuario):
    request = RequestFactory().get(reverse("sitio:configurar"))
    request.user = crear_usuario(rol=Rol.ADMINISTRACION)
    request.resolver_match = resolve(reverse("sitio:configurar"))
    grupos = {g.nombre: g for g in menu_trabajador(request)}
    assert grupos["Configuración"].actual
    actual = [e.texto for e in grupos["Configuración"].enlaces if e.actual]
    assert actual == ["Sitio público"]


@pytest.mark.parametrize(
    ("rol", "ve", "no_ve"),
    [
        (Rol.DUENO, ["Decisiones", "BI", reverse("usuarios:lista")], []),
        (
            Rol.ADMINISTRACION,
            ["Configuración", reverse("usuarios:lista"), reverse("sitio:configurar")],
            [reverse("ventas:bandeja"), reverse("inventario"), reverse("bitacora")],
        ),
    ],
)
def test_encabezado_de_trabajo_en_la_pagina(client, crear_usuario, con_totp, rol, ve, no_ve):
    client.force_login(con_totp(crear_usuario(rol=rol, nombre="Persona del equipo")))
    html = client.get(reverse("inicio")).content.decode()
    assert 'aria-label="Áreas de trabajo"' in html
    if rol == Rol.ADMINISTRACION:
        assert "data-grupo-menu" in html and "<summary" in html
    assert 'aria-controls="menu-principal"' in html and 'aria-expanded="false"' in html
    assert "Persona del equipo" in html and "tema-interno" in html
    assert f'href="{reverse("crear_cuenta")}"' not in html
    assert "boton-whatsapp" not in html
    for texto in ve:
        assert texto in html, texto
    for texto in no_ve:
        assert texto not in html, texto


def test_operario_no_ve_areas_de_gestion_en_la_pagina(client, crear_usuario):
    client.force_login(crear_usuario(rol=Rol.OPERARIO))
    html = client.get(reverse("produccion:escanear")).content.decode()
    assert f'href="{reverse("produccion:escanear")}"' in html
    for nombre in ("ventas:bandeja", "inventario", "materiales:lista", "tablero"):
        assert f'href="{reverse(nombre)}"' not in html, nombre
    for area in ("Ventas", "Abastecimiento", "Configuración"):
        assert f">{area}<" not in html


@pytest.mark.parametrize("nombre", ["analisis", "calidad_historicos", "motor_predictivo"])
def test_graficos_se_marca_en_analisis_y_motor(client, crear_usuario, con_totp, nombre):
    client.force_login(con_totp(crear_usuario(rol=Rol.DUENO)))
    html = client.get(reverse(nombre)).content.decode()
    nav = html.split('aria-label="Áreas de trabajo"', 1)[1].split("</nav>", 1)[0]
    assert re.search(rf'href="{reverse("analisis")}"[^>]*aria-current="page"[^>]*>Gráficos<', nav)


def test_graficos_no_aparece_para_quien_no_puede_abrir_el_analisis(crear_usuario):
    for rol in (Rol.ADMINISTRACION, Rol.JEFE_COMERCIAL, Rol.FINANZAS):
        assert reverse("analisis") not in [
            u for urls in _menu(crear_usuario(rol=rol)).values() for u in urls
        ]
