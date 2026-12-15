from hypothesis import given
from hypothesis import strategies as st

from motores.coincidencia import Pregunta, buscar, palabras


def test_sinonimos_tildes_y_palabras_clave_ponderadas():
    preguntas = [
        Pregunta(1, "¿Cuánto demora el envío?", "envío despacho", 2),
        Pregunta(2, "¿Dónde se retira el pedido?", "retiro local", 1),
    ]
    assert buscar("¿Y el DESPÁCHO?", preguntas, 2) == [1]
    assert buscar("mi consulta", preguntas, 2) == []
    assert buscar("y la", preguntas, 2) == []
    assert buscar("despacho", preguntas, 4) == []


def test_desempate_por_orden_y_limite_de_tres():
    preguntas = [
        Pregunta(indice, "Pedido", "pedido", orden) for indice, orden in enumerate([3, 1, 0, 2])
    ]
    assert buscar("pedido", preguntas, 2) == [2, 1, 3]


@given(st.lists(st.sampled_from(["envío", "mayorista", "consulta", "página", "catálogo"])))
def test_normalizacion_no_depende_de_mayusculas_orden_o_repeticiones(terminos):
    frase = " ".join(terminos)
    invertida = ", ".join(reversed(terminos)).upper()
    assert palabras(frase) == palabras(invertida)
    assert palabras(frase) == palabras(f"{frase} {frase}")
