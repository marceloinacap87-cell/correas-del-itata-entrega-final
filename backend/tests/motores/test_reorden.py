from datetime import date, timedelta
from decimal import Decimal

from motores.reorden import CondicionCompra, calcular_reorden


def test_quiebre_antes_de_llegada_y_lote_de_compra():
    hoy = date(2026, 8, 26)
    consumo = {hoy + timedelta(days=i): Decimal(4) for i in range(10)}
    resultado = calcular_reorden(
        hoy=hoy,
        disponible=Decimal(10),
        consumo_diario=Decimal(4),
        consumo_por_dia=consumo,
        llegadas={hoy + timedelta(days=5): Decimal(4)},
        condicion=CondicionCompra("Curtiembre", 5, Decimal(10), Decimal(125000)),
    )
    assert resultado.punto_reorden == 32
    assert resultado.fecha_quiebre == date(2026, 8, 28)
    assert resultado.requiere_alerta
    assert resultado.cantidad_posible == resultado.cantidad_objetivo == 30
    assert resultado.costo_neto == 3750000


def test_bodega_credito_y_tope_reducen_a_lotes_completos():
    hoy = date(2026, 9, 1)
    resultado = calcular_reorden(
        hoy=hoy,
        disponible=Decimal(10),
        consumo_diario=Decimal(30),
        consumo_por_dia={hoy: Decimal(230)},
        llegadas={},
        condicion=CondicionCompra(
            "Fragua", 0, Decimal(50), Decimal(1100), Decimal(200), Decimal(90000)
        ),
        espacio_disponible=Decimal(130),
    )
    assert resultado.cantidad_objetivo == 250
    assert resultado.cantidad_posible == 50
    assert set(resultado.restricciones) == {
        "espacio de bodega",
        "tope mensual del proveedor",
        "cupo de crédito",
    }
