"""Prueba de carga de RNF-02 y RNF-03 con Locust (no la recolecta pytest: sin prefijo test_).

Corre contra la app servida con Gunicorn y `config.settings.carga` (base `correas_carga`, ver
ese módulo). Los datos y las sesiones los entrega un JSON (variable CARGA_DATOS) con:

    {"sesiones": [{"correo", "rol", "id", "sessionid", "estaciones": [ids]}, ...],
     "pendientes": [números de pedidos por evaluar],
     "activos": [números de pedidos aprobados, confirmados o en producción],
     "ordenes": [números de órdenes de trabajo],
     "variantes": [ids de variantes]}

Las sesiones se crean por `manage.py shell` con `Client.force_login(usuario,
backend="django.contrib.auth.backends.ModelBackend")`: la prueba no automatiza el ingreso con
TOTP. El CSRF usa el patrón de doble envío de Django: una cookie `csrftoken` propia de 32
caracteres y la misma cadena en `X-CSRFToken`.

Ejemplo (desde backend/):
    CARGA_DATOS=ruta/datos.json uv run locust -f tests/carga/locustfile.py --headless \
        -u 20 -r 4 -t 5m --host http://127.0.0.1:8001 --csv ruta/carga --csv-full-history
"""

import json
import os
import random
import string
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from itertools import cycle
from typing import Any

from locust import HttpUser, between, task

AZAR = random.Random()  # noqa: S311  (elige escenarios, no es criptográfico)
_RUTA = os.environ.get("CARGA_DATOS", "")
DATOS: dict[str, Any] = {}
if _RUTA:
    with open(_RUTA, encoding="utf-8") as archivo:
        DATOS = json.load(archivo)

_POR_ROL: dict[str, list[dict[str, Any]]] = defaultdict(list)
for _sesion in DATOS.get("sesiones", []):
    _clave = "taller" if _sesion["rol"] == "operario" and _sesion["estaciones"] else _sesion["rol"]
    _POR_ROL[_clave].append(_sesion)
# Cada usuario virtual toma la siguiente sesión de su rol (se reparten en ronda).
_RONDAS = {rol: cycle(lista) for rol, lista in _POR_ROL.items()}

ESTADOS_BANDEJA = ["", "aprobado", "confirmado", "en_produccion", "pendiente_revision"]
CANALES = ["", "telefono", "whatsapp", "presencial", "portal"]


def _csrf() -> str:
    return "".join(AZAR.choices(string.ascii_letters + string.digits, k=32))


class _Base(HttpUser):
    abstract = True
    rol = ""
    wait_time = between(1, 3)

    def on_start(self) -> None:
        self.token = _csrf()
        self.client.cookies.set("csrftoken", self.token)
        if self.rol:
            self.sesion = next(_RONDAS[self.rol])
            self.client.cookies.set("sessionid", self.sesion["sessionid"])

    def _post_json(self, url: str, cuerpo: Any, nombre: str) -> Any:
        return self.client.post(
            url,
            data=json.dumps(cuerpo),
            headers={"Content-Type": "application/json", "X-CSRFToken": self.token},
            name=nombre,
        )

    def _get(self, url: str, nombre: str, **kwargs: Any) -> Any:
        # Sin seguir redirecciones: una redirección al ingreso es un error de la prueba.
        with self.client.get(
            url, name=nombre, allow_redirects=False, catch_response=True, **kwargs
        ) as respuesta:
            if respuesta.status_code != 200:
                respuesta.failure(f"HTTP {respuesta.status_code}")
        return respuesta


class Dueno(_Base):
    """Dueño: todo lo interno más simulación y Gantt."""

    rol = "dueno"
    weight = 3

    @task(3)
    def bandeja(self) -> None:
        self._get("/pedidos/", "pedidos: bandeja", params={"estado": AZAR.choice(ESTADOS_BANDEJA)})

    @task(2)
    def detalle(self) -> None:
        self._get(f"/pedidos/{AZAR.choice(DATOS['activos'])}/", "pedidos: detalle")

    @task(2)
    def evaluar(self) -> None:
        numero = AZAR.choice(DATOS["pendientes"])
        self._post_json(f"/api/v1/pedidos/{numero}/evaluacion/", {}, "api: evaluacion")

    @task(2)
    def simular(self) -> None:
        numero = AZAR.choice(DATOS["pendientes"] + DATOS["activos"])
        self._post_json("/api/v1/simulaciones/", {"numero": numero}, "api: simulacion")

    @task(2)
    def gantt(self) -> None:
        self._get("/api/v1/programacion/", "api: programacion (Gantt)")

    @task(1)
    def produccion(self) -> None:
        self._get("/produccion/", "produccion: bandeja")
        self._get(f"/produccion/orden/{AZAR.choice(DATOS['ordenes'])}/", "produccion: detalle OT")


class Comercial(_Base):
    """Operación comercial: bandeja con filtros, detalle y evaluación."""

    rol = "jefe_comercial"
    weight = 4

    @task(5)
    def bandeja(self) -> None:
        params = {"estado": AZAR.choice(ESTADOS_BANDEJA), "canal": AZAR.choice(CANALES)}
        if AZAR.random() < 0.3:
            params["buscar"] = AZAR.choice(["CL-0", "Ferretería", "Chillán", "Talca"])
        self._get("/pedidos/", "pedidos: bandeja", params=params)

    @task(4)
    def detalle(self) -> None:
        self._get(f"/pedidos/{AZAR.choice(DATOS['activos'])}/", "pedidos: detalle")

    @task(3)
    def evaluar(self) -> None:
        numero = AZAR.choice(DATOS["pendientes"])
        self._post_json(f"/api/v1/pedidos/{numero}/evaluacion/", {}, "api: evaluacion")


class Produccion(_Base):
    rol = "jefe_produccion"
    weight = 1

    @task(2)
    def produccion(self) -> None:
        self._get("/produccion/", "produccion: bandeja")

    @task(2)
    def orden(self) -> None:
        self._get(f"/produccion/orden/{AZAR.choice(DATOS['ordenes'])}/", "produccion: detalle OT")


class Bodega(_Base):
    rol = "jefe_bodega"
    weight = 1

    @task(2)
    def inventario(self) -> None:
        self._get("/inventario/", "inventario")


class Taller(_Base):
    """Operario con estación: lotes y sincronización de avances con claves nuevas."""

    rol = "taller"
    weight = 5
    wait_time = between(2, 5)

    def on_start(self) -> None:
        super().on_start()
        self.lotes: list[dict[str, Any]] = []

    @task(3)
    def lotes_api(self) -> None:
        respuesta = self._get("/api/taller/lotes/", "taller: lotes")
        if respuesta.status_code == 200:
            self.lotes = respuesta.json()["lotes"]

    @task(2)
    def sincronizar(self) -> None:
        if not self.lotes:
            self.lotes_api()
        propias = set(self.sesion["estaciones"])
        candidatos = [
            (lote["codigo"], estacion)
            for lote in self.lotes
            for estacion in lote["estaciones"]
            if estacion["id"] in propias and (estacion["por_iniciar"] or estacion["en_curso"])
        ]
        if not candidatos:
            return
        codigo, estacion = AZAR.choice(candidatos)
        # Como la PWA: con correas en curso solo se puede terminar; sin ellas, iniciar.
        tipo = "termino" if estacion["en_curso"] else "inicio"
        ahora = datetime.now(UTC).isoformat()
        evento = {
            "clave": str(uuid.uuid4()),
            "codigo": codigo,
            "estacion": estacion["id"],
            "tipo": tipo,
            "cantidad": 1,
            "ts_dispositivo": ahora,
        }
        # El mismo evento dos veces: el segundo debe volver como duplicado (idempotencia).
        cuerpo = {"usuario": self.sesion["id"], "eventos": [evento, dict(evento)]}
        with self.client.post(
            "/api/taller/sincronizar/",
            data=json.dumps(cuerpo),
            headers={"Content-Type": "application/json", "X-CSRFToken": self.token},
            name="taller: sincronizar",
            catch_response=True,
        ) as respuesta:
            if respuesta.status_code != 200:
                respuesta.failure(f"HTTP {respuesta.status_code}")
                return
            estados = [fila["estado"] for fila in respuesta.json()["resultados"]]
            # Un reintento devuelve "duplicado" si se aplicó, o el mismo conflicto si no.
            if estados not in (["aplicado", "duplicado"], ["conflicto", "conflicto"]):
                respuesta.failure(f"Idempotencia: {estados}")
            elif estados[0] == "conflicto":
                self.lotes = []  # saldo desactualizado: vuelve a leer los lotes
        # Ajusta el saldo local para no repetir sobre un saldo agotado.
        if tipo == "inicio":
            estacion["por_iniciar"] -= 1
            estacion["en_curso"] += 1
        else:
            estacion["en_curso"] -= 1


class Portal(_Base):
    """Cliente empresa: sus pedidos."""

    rol = "cliente_empresa"
    weight = 3

    @task
    def mis_pedidos(self) -> None:
        self._get("/portal/pedidos/", "portal: mis pedidos")


class Tienda(_Base):
    """Visitante anónimo de la tienda: inicio y carro (sin checkout, por sus límites)."""

    weight = 3

    @task(3)
    def inicio(self) -> None:
        self._get("/tienda/", "tienda: inicio")

    @task(1)
    def carro(self) -> None:
        with self.client.post(
            "/tienda/",
            data={
                "accion": "agregar",
                "variante": AZAR.choice(DATOS["variantes"]),
                "cantidad": AZAR.randint(1, 3),
            },
            headers={"X-CSRFToken": self.token, "Referer": self.host + "/tienda/"},
            name="tienda: agregar al carro",
            allow_redirects=False,
            catch_response=True,
        ) as respuesta:
            if respuesta.status_code not in (200, 302):
                respuesta.failure(f"HTTP {respuesta.status_code}")
