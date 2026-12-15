import json

import httpx
import pytest

from apps.integraciones.tributario import (
    ConsultaNoDisponible,
    VerificadorProveedor,
    VerificadorSimulado,
    obtener_verificador,
)
from motores.rut import formatear_rut

URL = "https://proveedor.example.test/consulta"


def test_simulacion_declara_su_fuente_y_no_saca_conclusiones_para_rut_desconocido():
    verificador = VerificadorSimulado()
    assert verificador.fuente == "simulado"
    assert verificador.consultar(formatear_rut(76_100_001)).inicio_actividades
    assert not verificador.consultar(formatear_rut(76_100_011)).inicio_actividades
    with pytest.raises(ConsultaNoDisponible):
        verificador.consultar(formatear_rut(76_500_001))


def test_proveedor_envia_rut_normalizado_y_lee_solo_el_contrato_configurado(respx_mock):
    consulta = respx_mock.post(URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "inicio_actividades": True,
                "vigente": True,
                "actividades": [{"codigo": "475201", "glosa": "Ferretería"}],
                "dato_extra": "Fuera del contrato",
            },
        )
    )
    resultado = VerificadorProveedor(URL, "token-de-prueba").consultar("76.100.001-2")
    assert json.loads(consulta.calls.last.request.content) == {"rut": "76100001-2"}
    assert resultado.actividades == (("475201", "Ferretería"),)


@pytest.mark.parametrize(
    "respuesta",
    [
        httpx.Response(503),
        httpx.Response(200, json={"vigente": False}),
        httpx.Response(
            200, json={"inicio_actividades": "false", "vigente": False, "actividades": []}
        ),
    ],
)
def test_proveedor_inaccesible_o_incompleto_devuelve_error_tecnico(respx_mock, respuesta):
    respx_mock.post(URL).mock(return_value=respuesta)
    with pytest.raises(ConsultaNoDisponible):
        VerificadorProveedor(URL, "token-de-prueba").consultar("76100001-2")


def test_fuera_de_demo_no_se_usa_simulacion_por_error(settings):
    settings.VERIFICADOR_TRIBUTARIO = "simulado"
    settings.VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA = False
    with pytest.raises(ConsultaNoDisponible):
        obtener_verificador()
