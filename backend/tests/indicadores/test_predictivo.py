from datetime import date
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
import time_machine
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.catalogo.models import Material
from apps.compras.models import DemandaHistorica
from apps.cuentas.models import Bitacora, Rol
from apps.indicadores.models import EjecucionPredictiva
from apps.indicadores.predictivo import ejecutar
from motores.proyeccion import desplazar_mes

pytestmark = pytest.mark.django_db


@pytest.fixture
def partida(crear_usuario, monkeypatch):
    monkeypatch.delenv("CLAVE_DEMO", raising=False)
    call_command("cargar_caso", forzar=True, stdout=StringIO())
    return crear_usuario()


def parametros():
    return {
        "desde": date(2024, 1, 1),
        "hasta": date(2026, 10, 1),
        "horizonte": 6,
        "fuente": "caso",
        "alfa": Decimal("0.3"),
        "color": "negro",
        "ajuste": Decimal(0),
        "mes_evento": None,
        "motivo": "",
        "clave": uuid4(),
    }


@time_machine.travel("2026-11-14 15:00:00+00:00", tick=False)
def test_ejecucion_caso_no_exige_datos_reales_ni_cambia_operacion(partida):
    antes = list(Material.objects.values_list("pk", "stock_fisico", "stock_reservado"))
    corrida = ejecutar(usuario=partida, **parametros())
    primero, *resto = corrida.resultado["pronostico"]
    regresion = corrida.resultado["regresion"]
    assert primero["corregido"] == regresion["cantidad"]
    assert regresion["muestras"] == 10
    assert len(regresion["pruebas"]) == 2
    assert all("corregido" not in fila for fila in resto)
    assert all("total_ridge" in fila for fila in corrida.resultado["plan"])
    assert all("neto_ridge" in fila for fila in corrida.resultado["materiales"])
    assert corrida.resultado["plan"]
    assert corrida.resultado["materiales"]
    assert corrida.resultado["origen"] == "Referencia mensual del caso; datos de partida"
    assert list(Material.objects.values_list("pk", "stock_fisico", "stock_reservado")) == antes
    assert Bitacora.objects.filter(accion="ejecutar_motor_predictivo").count() == 1


@time_machine.travel("2026-11-14 15:00:00+00:00", tick=False)
def test_idempotencia_y_version_inmutable(partida):
    p = parametros()
    uno = ejecutar(usuario=partida, **p)
    DemandaHistorica.objects.filter(periodo=p["hasta"]).update(correas=999)
    assert ejecutar(usuario=partida, **p).pk == uno.pk
    dos = ejecutar(usuario=partida, **{**p, "clave": uuid4()})
    assert dos.huella != uno.huella
    uno.refresh_from_db()
    assert uno.entrada["serie"][-1]["cantidad"] != "999"
    with pytest.raises(ValidationError, match="clave"):
        ejecutar(usuario=partida, **{**p, "horizonte": 3})


@pytest.mark.parametrize("rol", [Rol.ADMINISTRACION, Rol.OPERARIO, Rol.CLIENTE_EMPRESA])
def test_permiso_negativo(crear_usuario, rol):
    with pytest.raises(PermissionDenied):
        ejecutar(usuario=crear_usuario(rol=rol), **parametros())


def test_cierre_mensual_y_faltantes(partida):
    with time_machine.travel("2026-10-15", tick=False), pytest.raises(ValidationError):
        ejecutar(usuario=partida, **parametros())
    DemandaHistorica.objects.filter(periodo=date(2025, 3, 1)).delete()
    with time_machine.travel("2026-11-14", tick=False), pytest.raises(ValidationError):
        ejecutar(usuario=partida, **parametros())
    assert EjecucionPredictiva.objects.count() == 0


@time_machine.travel("2026-11-14", tick=False)
def test_ajuste_no_altera_ranking_y_requiere_motivo(partida):
    p = parametros()
    with pytest.raises(ValidationError):
        ejecutar(usuario=partida, **{**p, "ajuste": Decimal(20)})
    base = ejecutar(usuario=partida, **p)
    escenario = ejecutar(
        usuario=partida,
        **{
            **p,
            "clave": uuid4(),
            "ajuste": Decimal(20),
            "mes_evento": date(2026, 12, 1),
            "motivo": "Navidad",
        },
    )
    assert base.resultado["metricas"] == escenario.resultado["metricas"]
    for a, b in zip(base.resultado["pronostico"], escenario.resultado["pronostico"], strict=True):
        factor = Decimal("1.2") if a["periodo"] == "2026-12-01" else Decimal(1)
        assert Decimal(b["escenario"]) == Decimal(a["cantidad"]) * factor


@time_machine.travel("2026-11-14", tick=False)
def test_pantalla_csrf_privada_y_get_sin_escritura(partida, client, con_totp):
    client.force_login(con_totp(partida))
    url = reverse("motor_predictivo")
    assert client.get(url).status_code == 200
    assert EjecucionPredictiva.objects.count() == 0
    c = Client(enforce_csrf_checks=True)
    c.force_login(partida)
    assert c.post(url, {}).status_code == 403
    p = parametros()
    p["desde"], p["hasta"] = "2024-01", "2026-10"
    p["mes_evento"] = ""
    respuesta = client.post(url, p)
    assert respuesta.status_code == 302
    detalle = client.get(respuesta.url)
    assert detalle.status_code == 200
    assert b"MAE" in detalle.content
    assert b"No garantiza" in detalle.content


@time_machine.travel("2026-11-14", tick=False)
def test_serie_observada_no_rellena_meses_ausentes(partida):
    with pytest.raises(ValidationError):
        ejecutar(usuario=partida, **{**parametros(), "fuente": "entregas"})


@time_machine.travel("2026-11-14", tick=False)
def test_rollback_si_falla_auditoria(partida, monkeypatch):
    def fallar(*args, **kwargs):
        raise RuntimeError("Fallo controlado")

    monkeypatch.setattr("apps.indicadores.predictivo.registrar", fallar)
    with pytest.raises(RuntimeError):
        ejecutar(usuario=partida, **parametros())
    assert EjecucionPredictiva.objects.count() == 0


def test_modelo_no_admite_edicion_o_borrado(partida):
    with time_machine.travel("2026-11-14", tick=False):
        corrida = ejecutar(usuario=partida, **parametros())
    corrida.resultado = {}
    with pytest.raises(ValidationError):
        corrida.save()
    with pytest.raises(ValidationError):
        corrida.delete()


@time_machine.travel("2026-11-14", tick=False)
def test_firmes_atrasados_sin_fecha_y_superan_prevision(partida):
    from apps.catalogo.models import Variante
    from apps.ventas.models import Cliente, LineaPedido, Pedido

    empresa = Cliente.objects.get(codigo="CL-04")
    variante = Variante.objects.filter(color="negro").first()

    for numero, fecha, cantidad in [
        (7001, date(2026, 10, 1), 10000),
        (7002, None, 11),
        (7003, date(2029, 1, 1), 19),
    ]:
        pedido = Pedido.objects.create(
            numero=numero, cliente=empresa, estado="confirmado", fecha_comprometida=fecha
        )
        LineaPedido.objects.create(
            pedido=pedido, variante=variante, cantidad=cantidad, precio_neto=1000
        )
    corrida = ejecutar(usuario=partida, **parametros())
    noviembre = corrida.resultado["plan"][0]
    assert noviembre["firme"] >= 10000
    assert noviembre["adicional"] == "0"
    assert Decimal(noviembre["total"]) >= 10000
    assert any("sin fecha" in a for a in corrida.resultado["avisos_plan"])


@time_machine.travel("2026-11-14", tick=False)
def test_cortes_antiguos_no_se_presentan_como_plan_actual(partida):
    p = {**parametros(), "hasta": date(2025, 12, 1), "horizonte": 1}
    corrida = ejecutar(usuario=partida, **p)
    assert not corrida.resultado["plan"]
    assert not corrida.resultado["materiales"]


@time_machine.travel("2026-11-14", tick=False)
def test_cero_observado_exige_revision_vigente_y_no_cuatro_areas(partida):
    from apps.indicadores.historicos import revisar
    from apps.indicadores.predictivo import serie_desde

    inicio = date(2024, 11, 1)
    for i in range(24):
        revisar(
            usuario=partida,
            periodo=desplazar_mes(inicio, i),
            area="ventas",
            estado="completo",
            fuente="Libro del caso sin entregas",
            motivo="Prueba de cero",
            disponibilidad_revisada=False,
            clave=uuid4(),
        )
    corrida = ejecutar(usuario=partida, **{**parametros(), "fuente": "entregas", "desde": inicio})
    assert all(f["cantidad"] == "0" for f in corrida.resultado["pronostico"])
    revisar(
        usuario=partida,
        periodo=inicio,
        area="ventas",
        estado="parcial",
        fuente="Corrección",
        motivo="Falta cerrar",
        disponibilidad_revisada=False,
        clave=uuid4(),
    )
    serie, _ = serie_desde("entregas", inicio, date(2026, 10, 1))
    assert inicio not in serie


@time_machine.travel("2026-11-14", tick=False)
def test_errores_de_servicio_se_muestran_en_formulario(partida, client, con_totp):
    client.force_login(con_totp(partida))
    p = parametros()
    p.update(desde="2024-01", hasta="2026-11", mes_evento="")
    respuesta = client.post(reverse("motor_predictivo"), p)
    assert respuesta.status_code == 200
    assert respuesta.context["formulario"].errors


@pytest.mark.parametrize("rol", [Rol.OPERARIO, Rol.CLIENTE_EMPRESA, Rol.FINANZAS])
def test_vistas_no_exponen_datos_a_otro_rol(client, crear_usuario, con_totp, rol):
    client.force_login(con_totp(crear_usuario(rol=rol)))
    assert client.get(reverse("motor_predictivo")).status_code == 403
    assert client.get(reverse("motor_predictivo_detalle", args=[999])).status_code == 403


@time_machine.travel("2026-11-14", tick=False)
def test_sin_recetas_o_tiempos_muestra_limitacion(partida, monkeypatch):
    def sin_receta(*args, **kwargs):
        raise ValueError("Falta receta")

    monkeypatch.setattr("apps.indicadores.predictivo.materiales_por_correa", sin_receta)
    monkeypatch.setattr("apps.indicadores.predictivo.capacidad_excedida", sin_receta)
    corrida = ejecutar(usuario=partida, **parametros())
    assert "Falta receta" in corrida.resultado["avisos_plan"]
    assert all(f["capacidad_excedida"] is None for f in corrida.resultado["plan"])


@time_machine.travel("2026-11-14", tick=False)
def test_horizonte_invalido_no_crea_version(partida):
    with pytest.raises(ValidationError):
        ejecutar(usuario=partida, **{**parametros(), "horizonte": 7})


@pytest.mark.parametrize(
    ("rol", "vistas"),
    [
        (Rol.ADMINISTRACION, (True, True, True)),
        (Rol.JEFE_PRODUCCION, (False, True, False)),
        (Rol.JEFE_BODEGA, (False, False, True)),
        (Rol.JEFE_COMERCIAL, (True, False, False)),
    ],
)
@time_machine.travel("2026-11-14", tick=False)
def test_tablero_consulta_por_rol(client, partida, crear_usuario, con_totp, rol, vistas):
    corrida = ejecutar(usuario=partida, **parametros())
    client.force_login(con_totp(crear_usuario(rol=rol)))
    url = reverse("motor_predictivo")
    respuesta = client.get(url)
    assert respuesta.status_code == 200
    assert (
        tuple(
            respuesta.context[clave] for clave in ("ver_demanda", "ver_capacidad", "ver_materiales")
        )
        == vistas
    )
    grafico = respuesta.context["grafico"]
    assert (
        bool(grafico["pronostico"]),
        bool(grafico["carga"]),
        bool(grafico["materiales"]),
    ) == vistas
    assert respuesta.context["corrida"] == corrida
    assert ("Costo neto orientativo" in respuesta.content.decode()) == (rol == Rol.ADMINISTRACION)
    assert "Calcular y conservar escenario" not in respuesta.content.decode()
    assert client.post(url, {}).status_code == 403


def test_ridge_sin_historial_suficiente_y_sin_fuga_del_siguiente_mes():
    from motores.regresion_predictiva import evaluar_correccion

    meses = [desplazar_mes(date(2023, 1, 1), i) for i in range(33)]
    historial = {mes: Decimal(80 + 2 * i + i % 12) for i, mes in enumerate(meses)}
    previo = {mes: historial[mes] for mes in meses[:32]}
    base = previo[meses[20]]
    alfa = Decimal("0.3")
    corto = dict(list(previo.items())[:31])
    assert evaluar_correccion(corto, 1, alfa, base)["cantidad"] is None
    original = evaluar_correccion(historial, 1, alfa, base)
    historial[meses[-1]] += 500
    cambiado = evaluar_correccion(historial, 1, alfa, base)
    assert original["pruebas"][0]["ridge"] == cambiado["pruebas"][0]["ridge"]
    assert original["pruebas"][0]["directa"] == cambiado["pruebas"][0]["directa"]
    assert original["pruebas"][0]["observado"] != cambiado["pruebas"][0]["observado"]


@time_machine.travel("2026-11-14", tick=False)
def test_escenario_del_dueno_sigue_visible_al_cambiar_de_vista(
    client, partida, crear_usuario, con_totp
):
    from apps.cuentas.roles import cambiar_vista_dueno

    corrida = ejecutar(usuario=partida, **parametros())
    bodega = con_totp(crear_usuario(rol=Rol.JEFE_BODEGA))
    dueno = con_totp(cambiar_vista_dueno(partida, Rol.JEFE_BODEGA))
    url = reverse("motor_predictivo")
    for usuario in (dueno, bodega):
        client.force_login(usuario)
        respuesta = client.get(url)
        assert respuesta.context["corrida"] == corrida
        assert respuesta.context["ver_materiales"] is True
        assert "Calcular y conservar escenario" not in respuesta.content.decode()
