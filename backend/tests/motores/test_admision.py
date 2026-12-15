import pytest
from hypothesis import given
from hypothesis import strategies as st

from motores.admision import SituacionTributaria, evaluar
from motores.rut import formatear_rut


@pytest.mark.parametrize(
    "rut,inicio,vigente,codigo,admitida",
    [
        ("76.100.001-2", True, True, "151200", True),
        ("76.100.001-3", True, True, "151200", False),
        ("76.100.001-2", False, True, "151200", False),
        ("76.100.001-2", True, False, "151200", False),
        ("76.100.001-2", True, True, "620100", False),
    ],
)
def test_referencia(rut, inicio, vigente, codigo, admitida):
    resultado = evaluar(rut, SituacionTributaria(inicio, vigente, ((codigo, "Glosa"),)), {"151200"})
    assert resultado.admitida == admitida
    assert len(resultado.reglas) == 4
    assert bool(resultado.motivos) != admitida


@given(
    st.integers(1, 99_999_999),
    st.booleans(),
    st.booleans(),
    st.sets(st.integers(100_000, 999_999).map(str), max_size=10),
)
def test_admision_exige_todas_las_reglas(cuerpo, inicio, vigente, codigos):
    actividades = tuple((codigo, "Glosa") for codigo in codigos)
    permitido = {"151200", "475201"}
    situacion = SituacionTributaria(inicio, vigente, actividades)
    rut = formatear_rut(cuerpo)
    esperado = inicio and vigente and bool(codigos & permitido)
    assert evaluar(rut, situacion, permitido).admitida == esperado
    cambiado = "1" if rut[-1] == "0" else "0"
    assert not evaluar(rut[:-1] + cambiado, situacion, permitido).admitida
