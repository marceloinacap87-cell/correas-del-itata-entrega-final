"""Perfil de estrés escalonado del Informe 2 y retorno a la carga nominal."""

import os

from locust import LoadTestShape
from locustfile import Bodega, Comercial, Dueno, Portal, Produccion, Taller, Tienda

__all__ = ["Bodega", "Comercial", "Dueno", "Portal", "Produccion", "Taller", "Tienda"]


class EstresInforme2(LoadTestShape):
    def tick(self) -> tuple[int, float] | None:
        segundos = self.get_run_time()
        if os.getenv("ESTRES_REPETIR_RECUPERACION") == "1":
            if segundos < 60:
                return 80, 4
            if segundos < 360:
                return 20, 4
            return None
        etapa = int(segundos // 300)
        escalones = (20, 40, 60, 80, 20)
        if etapa >= len(escalones):
            return None
        return escalones[etapa], 4
