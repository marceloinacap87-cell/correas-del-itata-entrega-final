"""RUT chileno: normalización, dígito verificador (módulo 11) y validación."""

import re

_PATRON = re.compile(r"^(\d{1,8})-([\dK])$")


def digito_verificador(cuerpo: int) -> str:
    """Dígito verificador por módulo 11.

    Multiplica los dígitos de derecha a izquierda por 2, 3, 4, 5, 6, 7 (y vuelve a 2), suma y
    calcula 11 menos el resto de dividir por 11: 11 se escribe "0" y 10, "K".
    """
    suma, factor = 0, 2
    for digito in reversed(str(cuerpo)):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    return {11: "0", 10: "K"}.get(resto, str(resto))


def normalizar_rut(valor: str) -> str:
    """'76.100.001-k' -> '76100001-K'."""
    limpio = re.sub(r"[.\s]", "", valor or "").upper()
    if "-" not in limpio and len(limpio) > 1:
        limpio = f"{limpio[:-1]}-{limpio[-1]}"
    return limpio


def rut_es_valido(valor: str) -> bool:
    """Indica si el RUT, con o sin puntos, tiene formato válido y dígito verificador correcto."""
    coincidencia = _PATRON.match(normalizar_rut(valor))
    if not coincidencia:
        return False
    cuerpo, digito = coincidencia.groups()
    if int(cuerpo) == 0:
        return False
    return digito_verificador(int(cuerpo)) == digito


def formatear_rut(cuerpo: int) -> str:
    """RUT normalizado (sin puntos, con guion) a partir del cuerpo: 76100001 -> '76100001-2'."""
    return f"{cuerpo}-{digito_verificador(cuerpo)}"
