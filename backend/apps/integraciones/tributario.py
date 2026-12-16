"""Puerto de verificación tributaria y adaptadores de HU-97."""

from dataclasses import dataclass
from typing import Protocol

import httpx
from django.conf import settings

from motores.admision import SituacionTributaria
from motores.rut import formatear_rut, normalizar_rut, rut_es_valido

from .empresas_tributarias_demo import ficha_tributaria_demo


class ConsultaNoDisponible(Exception):
    """El proveedor no entregó antecedentes suficientes para tomar una decisión."""


class VerificadorTributario(Protocol):
    @property
    def fuente(self) -> str: ...

    def consultar(self, rut: str) -> SituacionTributaria: ...


class VerificadorSimulado:
    fuente = "simulado"
    _formal = SituacionTributaria(True, True, (("475201", "Ferretería"),))
    _casos = {
        **dict.fromkeys((formatear_rut(76_100_000 + n) for n in range(1, 11)), _formal),
        formatear_rut(76_100_011): SituacionTributaria(False, False),
        formatear_rut(76_100_012): SituacionTributaria(True, False, (("475201", "Ferretería"),)),
        formatear_rut(76_100_013): SituacionTributaria(True, True, (("620100", "Informática"),)),
    }

    def consultar(self, rut: str) -> SituacionTributaria:
        rut = normalizar_rut(rut)
        respuesta = ficha_tributaria_demo(rut)
        if respuesta:
            datos = respuesta["data"]
            return SituacionTributaria(
                datos["inicio_actividades"],
                datos["inicio_actividades"] and not datos["observaciones"]["termino_giro"],
                tuple(
                    (actividad["codigo"], actividad["glosa"]) for actividad in datos["actividades"]
                ),
            )
        ficha = self._casos.get(rut)
        if ficha is None:
            raise ConsultaNoDisponible("El RUT no está en la tabla de demostración.")
        return ficha


@dataclass(frozen=True)
class VerificadorProveedor:
    url: str
    token: str
    fuente: str = "proveedor"

    def consultar(self, rut: str) -> SituacionTributaria:
        if not rut_es_valido(rut):
            raise ValueError("RUT inválido.")
        if not self.url.startswith("https://") or not self.token:
            raise ConsultaNoDisponible("Falta configurar el proveedor tributario.")
        try:
            respuesta = httpx.post(
                self.url,
                json={"rut": normalizar_rut(rut)},
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=6.0,
            )
            respuesta.raise_for_status()
            datos = respuesta.json()
            inicio, vigente = datos["inicio_actividades"], datos["vigente"]
            actividades = datos["actividades"]
            if not isinstance(inicio, bool) or not isinstance(vigente, bool):
                raise ValueError
            if not isinstance(actividades, list):
                raise ValueError
            pares = []
            for actividad in actividades:
                codigo, glosa = actividad["codigo"], actividad["glosa"]
                if not (
                    isinstance(codigo, str)
                    and codigo.isascii()
                    and codigo.isdecimal()
                    and len(codigo) == 6
                    and isinstance(glosa, str)
                ):
                    raise ValueError
                pares.append((codigo, glosa[:200]))
        except (httpx.HTTPError, httpx.InvalidURL, KeyError, TypeError, ValueError) as error:
            raise ConsultaNoDisponible("No se pudo verificar la situación tributaria.") from error
        return SituacionTributaria(inicio, vigente, tuple(pares))


def obtener_verificador() -> VerificadorTributario:
    modo = settings.VERIFICADOR_TRIBUTARIO
    if modo == "simulado" and settings.VERIFICADOR_TRIBUTARIO_SIMULACION_HABILITADA:
        return VerificadorSimulado()
    if modo == "proveedor":
        return VerificadorProveedor(
            settings.VERIFICADOR_TRIBUTARIO_URL, settings.VERIFICADOR_TRIBUTARIO_TOKEN
        )
    raise ConsultaNoDisponible("El verificador tributario no está configurado.")
