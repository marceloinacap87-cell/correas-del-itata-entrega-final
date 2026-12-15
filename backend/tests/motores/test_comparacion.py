from datetime import date, time
from decimal import Decimal

from motores.capacidad import Calendario, Parametros, Tiempo
from motores.comparacion import Encargo, Insumo, comparar, resumen
from motores.promesa import ConfiguracionPromesa


def test_comparacion_mide_el_atraso_sobre_promesas_y_fechas_solicitadas():
    ingreso = date(2026, 11, 9)
    pedido = Encargo(1, ingreso, date(2026, 11, 11), "C4-L", 10, {"CUERO": Decimal(1)})
    insumos = {"CUERO": Insumo(Decimal(0), "Proveedor", 1, 1, Decimal(1), Decimal(10))}
    tiempos = [Tiempo("Corte", 1, "Operario", "C4-L", Decimal(100))]
    parametros = Parametros(480, Decimal(1), 0, 0, 0, frozenset())
    configuracion = ConfiguracionPromesa(time(8), 50, 0, time(14), 200)
    resultados = comparar(
        [pedido], insumos, tiempos, parametros, Calendario(), configuracion, retraso_proveedor=2
    )
    base = resultados["sin_sistema"][0]
    sistema = resultados["con_sistema"][0]
    assert base.entrega == sistema.entrega == date(2026, 11, 12)
    assert base.prometida == date(2026, 11, 11)
    assert sistema.prometida == date(2026, 11, 10)
    assert resumen([base])["fechas_acertadas"] == 1
    assert resumen([sistema])["error_medio_dias"] == 2
    assert resumen([sistema])["faltas_material"] == 1
