"""Validación Django y exportaciones del RUT chileno."""

from django.core.exceptions import ValidationError

from motores.rut import digito_verificador, formatear_rut, normalizar_rut, rut_es_valido

__all__ = ["digito_verificador", "formatear_rut", "normalizar_rut", "rut_es_valido", "validar_rut"]


def validar_rut(valor: str) -> None:
    """Validador de Django para el campo RUT."""
    if not rut_es_valido(valor):
        raise ValidationError("El RUT no es válido. Revise el número y el dígito verificador.")
