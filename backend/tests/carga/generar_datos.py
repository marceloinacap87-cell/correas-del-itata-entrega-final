# Genera datos de carga en correas_carga usando los servicios del dominio.
# Uso: python manage.py shell < generar_datos.py
#      (con DJANGO_SETTINGS_MODULE=config.settings.carga)
# Variable NUEVOS (entorno): pedidos nuevos a llevar a estado activo (por defecto 36).
import json
import os
import random
import uuid
from decimal import Decimal

from allauth.mfa.models import Authenticator
from django.conf import settings
from django.test import Client

from apps.catalogo.models import Material, Variante
from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import crear_usuario
from apps.inventario.models import TipoMovimiento
from apps.inventario.movimientos import registrar_movimiento
from apps.planificacion.estaciones import guardar_estacion
from apps.planificacion.evaluacion import evaluar_pedido
from apps.planificacion.models import Estacion
from apps.produccion.avances import registrar_avance
from apps.produccion.models import Lote, OrdenTrabajo, TipoAvance
from apps.produccion.services import generar_orden, limite_lote
from apps.ventas.aprobaciones import aprobar_pedido, confirmar_propuesta
from apps.ventas.models import Canal, Cliente, EstadoPedido, Pedido
from apps.ventas.services import LineaSolicitada, registrar_pedido, solicitar_pedido_portal

assert settings.DATABASES["default"]["NAME"] == "correas_carga", "Solo en la base de carga"
ESPACIO = uuid.UUID("9b0d1c4e-0000-4000-8000-00000000ca7a")
random.seed(20261110)
NUEVOS = int(os.environ.get("NUEVOS", "36"))
PENDIENTES = int(os.environ.get("PENDIENTES", "10"))
DOM = "carga.talabarteriachillan.test"


def clave(*partes):
    return uuid.uuid5(ESPACIO, ":".join(map(str, partes)))


dueno = Usuario.objects.get(correo="rodrigo.sepulveda@talabarteriachillan.test")
admin = Usuario.objects.get(correo="carolina.riquelme@talabarteriachillan.test")


# 1) Usuarios internos (20) y clientes empresa con cuenta de portal (5).
def usuario(alias, nombre, rol, cliente=None):
    correo = f"{alias}@{DOM}"
    u = Usuario.objects.filter(correo=correo).first()
    if u is None:
        u = crear_usuario(
            actor=dueno,
            correo=correo,
            nombre=nombre,
            rol=rol,
            cliente=cliente,
            motivo="Usuario de prueba de carga",
        )
    return u


internos = [dueno, admin] + list(
    Usuario.objects.filter(
        correo__in=[
            "luis.fuentes@talabarteriachillan.test",
            "daniela.toro@talabarteriachillan.test",
        ]
    )
)
internos.append(usuario("duena2", "Dueña de carga", Rol.DUENO))
internos += [usuario(f"comercial{i}", f"Comercial {i}", Rol.JEFE_COMERCIAL) for i in range(1, 4)]
internos.append(usuario("produccion", "Jefe de producción", Rol.JEFE_PRODUCCION))
internos.append(usuario("bodega", "Jefe de bodega", Rol.JEFE_BODEGA))
operarios_nuevos = [usuario(f"operario{i}", f"Operario {i}", Rol.OPERARIO) for i in range(1, 11)]
internos += operarios_nuevos
assert len(internos) == 20, len(internos)
for u in internos:
    if not Authenticator.objects.filter(user=u, type=Authenticator.Type.TOTP).exists():
        # TOTP de prueba (secreto aleatorio, nunca se usa para ingresar).
        Authenticator.objects.create(
            user=u, type=Authenticator.Type.TOTP, data={"secret": uuid.uuid4().hex[:32].upper()}
        )
clientes = list(Cliente.objects.filter(codigo__startswith="CL-").order_by("codigo"))
portal = [
    usuario(f"cliente{i}", f"Compras {c.codigo}", Rol.CLIENTE_EMPRESA, c)
    for i, c in enumerate(clientes[:5], 1)
]

# 2) Estaciones: cada una con un operario responsable.
luis = Usuario.objects.get(correo="luis.fuentes@talabarteriachillan.test")
daniela = Usuario.objects.get(correo="daniela.toro@talabarteriachillan.test")
responsables = [luis, *operarios_nuevos[:4], daniela, *operarios_nuevos[4:6]]
for estacion, resp in zip(Estacion.objects.order_by("orden"), responsables, strict=True):
    if estacion.responsable_id != resp.pk:
        estacion.responsable = resp
        guardar_estacion(usuario=dueno, estacion=estacion)

# 3) Stock suficiente con entradas de inventario (movimientos idempotentes).
entradas = {
    "CUE-NEG": "300",
    "CUE-CAF": "300",
    "CUE-MIE": "200",
    "HEB-EST": "20000",
    "HEB-FRA": "3000",
    "REM-PAS": "60000",
    "HIL-TIN": "60",
}
for codigo, cantidad in entradas.items():
    m = Material.objects.get(codigo=codigo)
    registrar_movimiento(
        usuario=dueno,
        material_id=m.pk,
        tipo=TipoMovimiento.ENTRADA,
        cantidad=Decimal(cantidad),
        clave=clave("entrada", codigo),
        motivo="Compra de prueba de carga",
        referencia="Carga",
    )

# 4) Pedidos nuevos: registrar, evaluar, aprobar; parte confirmar; orden y avances.
variantes = list(Variante.objects.select_related("producto").order_by("pk"))
canales = [Canal.TELEFONO, Canal.WHATSAPP, Canal.PRESENCIAL]
actores_comerciales = [u for u in internos if u.rol == Rol.JEFE_COMERCIAL]
for i in range(NUEVOS):
    cliente = clientes[i % len(clientes)]
    lineas = [
        LineaSolicitada(variante=v, cantidad=random.randint(20, 40))
        for v in random.sample(variantes, random.randint(1, 3))
    ]
    lineas[0] = LineaSolicitada(variante=lineas[0].variante, cantidad=random.randint(50, 70))
    actor = actores_comerciales[i % len(actores_comerciales)]
    p = registrar_pedido(
        usuario=actor,
        cliente=cliente,
        canal=canales[i % 3],
        lineas=lineas,
        clave_operacion=clave("pedido", i),
    ).pedido
    if p.estado in (EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO):
        r = evaluar_pedido(usuario=actor, numero=p.numero)
        aprobar_pedido(
            usuario=dueno,
            numero=p.numero,
            fecha=r.fecha_entrega,
            motivo="Prueba de carga",
            autoriza_credito=True,
            sin_visto_bueno=True,
        )
    p.refresh_from_db()
    if i % 3 != 0 and p.estado == EstadoPedido.APROBADO:
        confirmar_propuesta(usuario=dueno, numero=p.numero)

# Órdenes para todos los confirmados (incluidos los 6 del caso) y avances en dos de cada tres.
estaciones = list(Estacion.objects.filter(activa=True).order_by("orden"))
for j, p in enumerate(Pedido.objects.filter(estado=EstadoPedido.CONFIRMADO).order_by("numero")):
    orden = generar_orden(
        usuario=dueno,
        numero_pedido=p.numero,
        maximo=limite_lote(),
        clave=clave("orden", p.numero),
        sin_reserva_completa=True,
        motivo="Prueba de carga",
    )
    if j % 3 == 2:
        continue
    for lote in orden.lotes.order_by("posicion"):
        # Corte: inicia todo y termina el 80 %; las siguientes, un poco menos cada vez,
        # para que cada estación tenga saldo por iniciar y en curso durante la prueba.
        disponible = lote.cantidad
        for k, est in enumerate(estaciones[:4]):
            ini = disponible if k == 0 else max(1, disponible * 3 // 4)
            fin = max(1, ini * 4 // 5)
            if ini < 1 or fin < 1 or fin > ini:
                break
            registrar_avance(
                usuario=est.responsable,
                codigo=lote.codigo_qr,
                estacion_id=est.pk,
                tipo=TipoAvance.INICIO,
                cantidad=ini,
                clave=clave("ini", lote.pk, est.pk),
            )
            registrar_avance(
                usuario=est.responsable,
                codigo=lote.codigo_qr,
                estacion_id=est.pk,
                tipo=TipoAvance.TERMINO,
                cantidad=fin,
                clave=clave("fin", lote.pk, est.pk),
            )
            disponible = fin

# 5) Pedidos pendientes de revisión (para evaluar por la API): internos y del portal.
for i in range(PENDIENTES):
    lineas = [LineaSolicitada(variante=random.choice(variantes), cantidad=random.randint(50, 80))]
    if i % 2:
        cuenta = portal[i % len(portal)]
        solicitar_pedido_portal(usuario=cuenta, lineas=lineas, clave_operacion=clave("portal", i))
    else:
        registrar_pedido(
            usuario=actores_comerciales[i % len(actores_comerciales)],
            cliente=clientes[i % len(clientes)],
            canal=Canal.TELEFONO,
            lineas=lineas,
            clave_operacion=clave("pendiente", i),
        )

# 6) Sesiones (ModelBackend) para Locust y datos de referencia.
sesiones = []
for u in [*internos, *portal]:
    c = Client()
    c.force_login(u, backend="django.contrib.auth.backends.ModelBackend")
    sesiones.append(
        {
            "correo": u.correo,
            "rol": u.rol,
            "id": u.pk,
            "sessionid": c.cookies["sessionid"].value,
            "estaciones": [e.pk for e in estaciones if e.responsable_id == u.pk],
        }
    )
estados = {}
for e in Pedido.objects.values_list("estado", flat=True):
    estados[e] = estados.get(e, 0) + 1
activos = [EstadoPedido.APROBADO, EstadoPedido.CONFIRMADO, EstadoPedido.EN_PRODUCCION]
datos = {
    "sesiones": sesiones,
    "estados": estados,
    "pendientes": list(
        Pedido.objects.filter(
            estado__in=[EstadoPedido.PENDIENTE_REVISION, EstadoPedido.EVALUADO]
        ).values_list("numero", flat=True)
    ),
    "activos": list(Pedido.objects.filter(estado__in=activos).values_list("numero", flat=True)),
    "ordenes": list(OrdenTrabajo.objects.values_list("numero", flat=True)),
    "ordenes_activas": OrdenTrabajo.objects.filter(pedido__estado__in=activos).count(),
    "lotes": Lote.objects.count(),
    "variantes": [v.pk for v in variantes],
}
print("DATOS_CARGA=" + json.dumps(datos))
