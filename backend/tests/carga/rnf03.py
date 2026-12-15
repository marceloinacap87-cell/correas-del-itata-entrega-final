# RNF-03: evaluar y simular por HTTP contra Gunicorn (base correas_carga, 30 OT activas).
# Uso: uv run python rnf03.py <datos.json> <salida.json>
import json
import os
import statistics
import sys
import time

import requests

datos = json.load(open(sys.argv[1], encoding="utf-8"))
dueno = next(s for s in datos["sesiones"] if s["rol"] == "dueno")
s = requests.Session()
s.cookies.set("sessionid", dueno["sessionid"])
s.cookies.set("csrftoken", "c" * 32)
h = {"X-CSRFToken": "c" * 32, "Content-Type": "application/json"}
URL = os.environ.get("CARGA_URL", "http://127.0.0.1:8001")


def medir(nombre, llamadas):
    tiempos, estados, muestra = [], {}, None
    for url, cuerpo in llamadas:
        t = time.perf_counter()
        r = s.post(URL + url, data=json.dumps(cuerpo), headers=h)
        tiempos.append(time.perf_counter() - t)
        estados[r.status_code] = estados.get(r.status_code, 0) + 1
        muestra = muestra or r.json()
    tiempos.sort()
    p95 = tiempos[max(0, int(len(tiempos) * 0.95) - 1)]
    return {
        "nombre": nombre,
        "n": len(tiempos),
        "estados": estados,
        "p50_ms": round(statistics.median(tiempos) * 1000, 1),
        "p95_ms": round(p95 * 1000, 1),
        "max_ms": round(tiempos[-1] * 1000, 1),
        "muestra": {k: muestra[k] for k in list(muestra)[:4]}
        if isinstance(muestra, dict)
        else None,
    }


pend, act = datos["pendientes"], datos["activos"]
evaluar = [(f"/api/v1/pedidos/{n}/evaluacion/", {}) for n in pend] * 10
simular = [("/api/v1/simulaciones/", {"numero": n}) for n in pend + act] * 2
gantt_r = s.get(URL + "/api/v1/programacion/").json()
res = {
    "ordenes_activas": datos["ordenes_activas"],
    "pedidos_programados_en_gantt": gantt_r["resumen"],
    "evaluar": medir("evaluar", evaluar),
    "simular": medir("simular", simular),
}
json.dump(res, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
