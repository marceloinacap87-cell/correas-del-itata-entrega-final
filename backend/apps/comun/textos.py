"""Recortes de texto visibles."""


def recortar(texto: str, maximo: int) -> str:
    """Acorta `texto` a `maximo` caracteres y marca el corte con puntos suspensivos."""
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"
