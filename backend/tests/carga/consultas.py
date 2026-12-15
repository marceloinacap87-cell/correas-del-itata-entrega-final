# Cuenta consultas SQL por vista de listado en la base de carga.
# Uso: python manage.py shell < consultas.py
import collections
import json
import re

from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.cuentas.models import Usuario
from apps.produccion.models import OrdenTrabajo
from apps.ventas.models import Pedido

assert settings.DATABASES["default"]["NAME"] == "correas_carga"
dueno = Usuario.objects.get(correo="rodrigo.sepulveda@talabarteriachillan.test")
cliente = Usuario.objects.get(correo="cliente1@carga.talabarteriachillan.test")
operario = Usuario.objects.get(correo="luis.fuentes@talabarteriachillan.test")
interno = Client()
interno.force_login(dueno, backend="django.contrib.auth.backends.ModelBackend")
portal = Client()
portal.force_login(cliente, backend="django.contrib.auth.backends.ModelBackend")
taller = Client()
taller.force_login(operario, backend="django.contrib.auth.backends.ModelBackend")
orden = OrdenTrabajo.objects.order_by("-lotes__cantidad").first()
num_lotes = orden.lotes.count()
pedido = Pedido.objects.order_by("-numero").first()

vistas = [
    ("bandeja pedidos", interno, "/pedidos/"),
    ("bandeja pedidos filtro", interno, "/pedidos/?estado=en_produccion"),
    ("detalle pedido", interno, f"/pedidos/{pedido.numero}/"),
    ("bandeja produccion", interno, "/produccion/"),
    (f"detalle OT ({num_lotes} lotes)", interno, f"/produccion/orden/{orden.numero}/"),
    ("inventario", interno, "/inventario/"),
    ("compras ordenes", interno, "/compras/ordenes/"),
    ("compras proyeccion", interno, "/compras/proyeccion/"),
    ("portal mis pedidos", portal, "/portal/pedidos/"),
    ("gantt html", interno, "/planificacion/gantt/"),
    ("gantt api", interno, "/api/v1/programacion/"),
    ("taller lotes api", taller, "/api/taller/lotes/"),
    ("tienda inicio", Client(), "/tienda/"),
]
resultado = {
    "pedidos": Pedido.objects.count(),
    "ordenes": OrdenTrabajo.objects.count(),
    "vistas": {},
}
for nombre, c, url in vistas:
    c.get(url)  # calienta caché de sesión y contenido
    with CaptureQueriesContext(connection) as q:
        r = c.get(url)
    tablas = collections.Counter(
        re.sub(r"\d+", "N", x["sql"].split(" WHERE ")[0])[:120] for x in q.captured_queries
    )
    repetidas = {k: v for k, v in tablas.items() if v > 2}
    resultado["vistas"][nombre] = {
        "estado": r.status_code,
        "consultas": len(q),
        "repetidas": repetidas,
    }
print("CONSULTAS=" + json.dumps(resultado, ensure_ascii=False))
