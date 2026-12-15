"""Experimento HU87: únicamente en la SQLite demo aislada."""

import json
import os
import sqlite3
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import django


def main() -> None:
    base = Path.cwd()
    sys.path.insert(0, str(base))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.demo"
    django.setup()
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone

    from apps.compras.models import DemandaHistorica
    from apps.cuentas.models import Usuario
    from apps.indicadores.predictivo import ejecutar
    from motores.predictivo import evaluar
    from motores.proyeccion import desplazar_mes

    assert settings.ES_DEMO_LOCAL and settings.WEBPAY_MODO == "falso"
    db = Path(settings.DATABASES["default"]["NAME"])
    backup = db.with_name("respaldo_antes_hu87.sqlite3")
    if not backup.exists():
        with sqlite3.connect(db) as src, sqlite3.connect(backup) as dst:
            src.backup(dst)
    call_command("migrate", interactive=False, verbosity=0)
    usuario = Usuario.objects.filter(rol="dueno", is_active=True).first()
    assert usuario is not None
    hasta = desplazar_mes(timezone.localdate().replace(day=1), -1)
    serie = {
        p: Decimal(q)
        for p, q in DemandaHistorica.objects.filter(periodo__lte=hasta)
        .order_by("periodo")
        .values_list("periodo", "correas")
    }
    assert len(serie) >= 24
    costos = []
    for _ in range(5):
        t = time.perf_counter()
        resultado = evaluar(serie, horizonte=6)
        costos.append(time.perf_counter() - t)
    inicio = time.perf_counter()
    corrida = ejecutar(
        usuario=usuario,
        desde=min(serie),
        hasta=max(serie),
        horizonte=6,
        fuente="caso",
        alfa=Decimal("0.3"),
        color="negro",
        ajuste=Decimal(20),
        mes_evento=date(2026, 12, 1),
        motivo="Escenario de campaña de Navidad",
        clave=uuid4(),
    )
    duracion = time.perf_counter() - inicio
    with connection.cursor() as cursor:
        assert cursor.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    informe = {
        "historia": "HU-87",
        "meses": len(serie),
        "fuente": "Referencia del caso",
        "metodo": resultado["metodo"],
        "metricas": resultado["metricas"],
        "cortes": len(resultado["cortes"]),
        "tiempos_nucleo_segundos": costos,
        "servicio_segundos": duracion,
        "url_local": f"/analisis/motor/{corrida.pk}/",
        "integridad_sqlite": True,
        "ejecucion": corrida.pk,
        "resultado": corrida.resultado,
    }
    (Path("evidencia/hu87/experimento_caso.json")).write_text(
        json.dumps(informe, default=str, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in informe.items() if k != "resultado"}, default=str, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
