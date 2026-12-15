"""Ahorro de cuero del plan frente al rendimiento declarado por el dueño y dibujo de la piel."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.catalogo.models import Material, TipoMaterial, Unidad
from apps.compras.models import Proveedor, ProveedorMaterial
from apps.produccion.corte import ahorro_cuero, dibujo_piel
from motores.corte import LineaCorte, ParametrosCorte, sugerir_corte

DIMENSIONES = {"largo_piel_cm": 250, "ancho_piel_cm": 63, "columnas_3": 20, "columnas_4": 15}


def _referencia_1000():
    mezcla = {90: 150, 100: 350, 110: 300, 120: 200}
    lineas = [LineaCorte(4, "negro", largo, n) for largo, n in mezcla.items()]
    return sugerir_corte(lineas, ParametrosCorte())


@pytest.mark.django_db
def test_ahorro_en_pieles_y_pesos_con_precio_del_proveedor_principal():
    material = Material.objects.create(
        codigo="CUE-NEG",
        nombre="Cuero negro",
        tipo=TipoMaterial.CUERO,
        color="negro",
        unidad=Unidad.PIEL,
    )
    for nombre, precio, respaldo in (("Principal", 125_000, False), ("Respaldo", 145_000, True)):
        proveedor = Proveedor.objects.create(nombre=nombre, condicion_pago="Contado")
        ProveedorMaterial.objects.create(
            proveedor=proveedor,
            material=material,
            plazo_dias=7,
            plazo_peak_dias=12,
            lote_minimo=1,
            precio_neto=precio,
            es_respaldo=respaldo,
        )
    (ahorro,) = ahorro_cuero(_referencia_1000())
    assert ahorro.correas_por_piel == 30
    assert ahorro.pieles_taller.quantize(Decimal("0.01")) == Decimal("34.97")
    assert ahorro.pieles_plan.quantize(Decimal("0.01")) == Decimal("33.33")
    assert ahorro.ahorro_pct.quantize(Decimal("0.1")) == Decimal("4.7")
    assert ahorro.precio_piel == 125_000
    assert ahorro.ahorro_pesos == (ahorro.ahorro_pieles * 125_000).quantize(Decimal(1))


@pytest.mark.django_db
def test_sin_linea_base_para_3_cm_no_inventa_ahorro():
    grupos = sugerir_corte([LineaCorte(3, "cafe", 100, 40)], ParametrosCorte())
    assert ahorro_cuero(grupos) == []


def test_dibujo_respeta_columnas_y_largo_de_la_piel():
    (grupo,) = _referencia_1000()
    piel = dibujo_piel(grupo, grupo.columnas, DIMENSIONES)
    assert piel is not None
    assert len(piel.franjas) == 15
    assert all(f.fin <= 250 for f in piel.franjas)
    assert piel.franjas[-1].y + piel.alto_columna <= 63
    assert 0 < piel.uso_pct <= 100


def test_dibujo_sin_dimensiones_o_columnas():
    grupo = SimpleNamespace(ancho_cm=5)
    assert dibujo_piel(grupo, [], None) is None
    assert dibujo_piel(grupo, [], DIMENSIONES) is None
