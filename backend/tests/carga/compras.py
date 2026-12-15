import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.compras.models import OrdenCompra, ProveedorMaterial
from apps.compras.ordenes import aprobar_orden, emitir_orden, recibir_linea
from apps.cuentas.models import Usuario

assert settings.DATABASES["default"]["NAME"] == "correas_carga"
d = Usuario.objects.get(correo="rodrigo.sepulveda@talabarteriachillan.test")
c = Client()
c.force_login(d, backend="django.contrib.auth.backends.ModelBackend")
ofertas = list(
    ProveedorMaterial.objects.filter(
        material__codigo__in=["REM-PAS", "HEB-EST"], proveedor__cupo_credito__isnull=True
    )
)
E = uuid.UUID("9b0d1c4e-0000-4000-8000-0000000c0e9a")


def crear(n):
    for i in range(n):
        o = ofertas[i % len(ofertas)]
        orden = aprobar_orden(
            usuario=d,
            oferta_id=o.pk,
            cantidad=Decimal(o.lote_minimo),
            fecha=timezone.localdate() + timedelta(days=5),
            clave=uuid.uuid5(E, f"oc{i}"),
        )
        if orden.estado == "aprobada":
            emitir_orden(usuario=d, orden_id=orden.pk)
            linea = orden.lineas.first()
            recibir_linea(
                usuario=d,
                linea_id=linea.pk,
                aceptada=Decimal(o.lote_minimo) / 2,
                rechazada=Decimal(0),
                motivo="Parcial",
                clave=uuid.uuid5(E, f"rc{i}"),
            )


def contar(url):
    c.get(url)
    with CaptureQueriesContext(connection) as q:
        r = c.get(url)
    return r.status_code, len(q)


crear(1)
a = (OrdenCompra.objects.count(), contar("/compras/ordenes/"), contar("/inventario/"))
crear(14)
b = (OrdenCompra.objects.count(), contar("/compras/ordenes/"), contar("/inventario/"))
print("COMPRAS=", a, b)
