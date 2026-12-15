"""Pruebas de la línea de tiempo y trazabilidad del pedido (HU-109, T16.5)."""

import time
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.models import Rol
from apps.cuentas.services import registrar
from apps.facturacion.models import DocumentoTributario, EstadoDocumento, TipoDocumento
from apps.flujo.trazabilidad import linea_de_tiempo
from apps.planificacion.models import Estacion
from apps.produccion.models import (
    EstadoProduccion,
    Lote,
    OrdenTrabajo,
    RegistroAvance,
    TipoAvance,
)
from apps.ventas.models import (
    Canal,
    Despacho,
    EstadoDespacho,
    EstadoPedido,
    LineaPedido,
    MedioDespacho,
    Pedido,
)

pytestmark = pytest.mark.django_db

CLAVES_ORDENADAS = [
    "registro",
    "evaluacion",
    "visto_bueno",
    "aprobacion",
    "confirmacion",
    "ordenes",
    "avances",
    "recepcion",
    "despachos",
    "entrega",
    "documentos",
]


def _pedido_completo(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, nombre="Rodrigo Dueño"))
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Camila Comercial")
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Pedro Bodega")
    produccion = crear_usuario(rol=Rol.JEFE_PRODUCCION, nombre="Sofía Producción")
    operario = crear_usuario(rol=Rol.OPERARIO, nombre="Luis Operario")
    finanzas = con_totp(crear_usuario(rol=Rol.FINANZAS, nombre="Carla Finanzas"))

    estacion = Estacion.objects.create(nombre="Corte", orden=1, responsable=operario)
    pedido = Pedido.objects.create(
        numero=950,
        cliente=empresa,
        canal=Canal.PORTAL,
        estado=EstadoPedido.ENTREGADO,
        creado_por=comercial,
        aprobado_por=dueno,
        fecha_sugerida=timezone.localdate(),
        fecha_comprometida=timezone.localdate(),
    )
    linea = LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=100, precio_neto=Decimal("10000")
    )
    orden = OrdenTrabajo.objects.create(
        numero=950,
        pedido=pedido,
        creada_por=produccion,
        estado=EstadoProduccion.TERMINADO,
        clave_operacion=uuid4(),
    )
    lote = Lote.objects.create(
        orden=orden,
        linea_pedido=linea,
        posicion=1,
        cantidad=100,
        estado=EstadoProduccion.TERMINADO,
    )
    for tipo in (TipoAvance.INICIO, TipoAvance.TERMINO):
        RegistroAvance.objects.create(
            lote=lote,
            estacion=estacion,
            usuario=operario,
            tipo=tipo,
            cantidad=100,
            clave_cliente=uuid4(),
            ocurrido_en=timezone.now(),
        )
    despacho = Despacho.objects.create(
        pedido=pedido,
        creado_por=comercial,
        fecha=timezone.localdate(),
        medio=MedioDespacho.RETIRO,
        bultos=2,
        estado=EstadoDespacho.ENTREGADO,
        resuelto_en=timezone.now(),
        clave_operacion=uuid4(),
    )
    documento = DocumentoTributario.objects.create(
        despacho=despacho,
        tipo=TipoDocumento.FACTURA,
        estado=EstadoDocumento.EMITIDO,
        folio=4321,
        neto=1000000,
        iva=190000,
        total=1190000,
        detalle={},
        ambiente="prueba",
        fecha_emision=timezone.localdate(),
        siguiente_envio=timezone.now(),
    )

    registrar(comercial, "registrar_pedido", pedido)
    registrar(comercial, "evaluar_pedido", pedido)
    registrar(bodega, "dar_visto_bueno_materiales", pedido, "Stock confirmado")
    registrar(dueno, "aprobar_pedido", pedido)
    registrar(comercial, "confirmar_propuesta", pedido)
    registrar(produccion, "generar_orden_trabajo", orden)
    registrar(bodega, "recibir_lote", lote, "100 conformes")
    registrar(comercial, "registrar_despacho", despacho)
    registrar(comercial, "resolver_despacho", despacho)
    registrar(finanzas, "solicitar_documento", documento)

    return {
        "dueno": dueno,
        "comercial": comercial,
        "bodega": bodega,
        "produccion": produccion,
        "operario": operario,
        "finanzas": finanzas,
        "pedido": pedido,
        "estacion": estacion,
        "lote": lote,
    }


def test_linea_de_tiempo_recorre_las_11_etapas_con_responsable_y_rol(
    client, crear_usuario, con_totp, empresa, variante
):
    """CA-109.1, CA-109.2 y CA-109.3: todas las etapas en orden desde bitácora y registros."""
    datos = _pedido_completo(crear_usuario, con_totp, empresa, variante)
    pedido = datos["pedido"]
    dueno = datos["dueno"]

    hitos = linea_de_tiempo(pedido, dueno)
    assert [h.clave for h in hitos] == CLAVES_ORDENADAS
    assert all(h.estado == "completado" for h in hitos)

    por_clave = {h.clave: h for h in hitos}
    assert por_clave["evaluacion"].responsable == "Camila Comercial"
    assert por_clave["evaluacion"].rol_activo == "Jefe comercial"
    assert por_clave["visto_bueno"].responsable == "Pedro Bodega"
    assert por_clave["visto_bueno"].rol_activo == "Jefe de bodega"
    assert por_clave["aprobacion"].responsable == "Rodrigo Dueño"
    assert por_clave["ordenes"].responsable == "Sofía Producción"
    assert por_clave["ordenes"].rol_activo == "Jefe de producción"
    assert "Corte: 100 terminadas (100 iniciadas)" in por_clave["avances"].detalle
    assert por_clave["recepcion"].responsable == "Pedro Bodega"
    assert "4321" in por_clave["documentos"].detalle
    assert "$1.190.000" in por_clave["documentos"].detalle

    client.force_login(dueno)
    respuesta = client.get(reverse("ventas:trazabilidad", args=[pedido.numero]))
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "Trazabilidad · Pedido N° 950" in html
    assert "$1.000.000" in html
    assert "$1.190.000" in html
    # Cada enlace generado responde 200 para el dueño.
    for hito in hitos:
        if hito.enlace:
            assert client.get(hito.enlace).status_code == 200, hito.enlace


@pytest.mark.parametrize("clave_rol", ["bodega", "produccion"])
def test_jefe_sin_permiso_de_importes_no_ve_montos_en_html_ni_pdf(
    client, crear_usuario, con_totp, empresa, variante, clave_rol
):
    """CA-109.4: jefaturas sin ventas.ver_importes ven la línea completa pero nunca montos."""
    datos = _pedido_completo(crear_usuario, con_totp, empresa, variante)
    usuario = datos[clave_rol]
    pedido = datos["pedido"]

    client.force_login(usuario)
    url = reverse("ventas:trazabilidad", args=[pedido.numero])
    html = client.get(url).content.decode()
    assert "Trazabilidad · Pedido N° 950" in html
    assert "4321" in html
    assert "$1.190.000" not in html
    assert "$1.000.000" not in html
    assert "$" not in html.split("<main", 1)[1]

    with patch("apps.flujo.views.generar_pdf", return_value=None):
        html_pdf = client.get(f"{url}?formato=pdf").content.decode()
    assert "4321" in html_pdf
    assert "$1.190.000" not in html_pdf
    assert "$1.000.000" not in html_pdf
    assert "$" not in html_pdf


def test_etapas_pendientes_y_encargo_tienda(crear_usuario, con_totp, empresa):
    """CA-109.5: etapas sin hito aparecen como pendientes; tienda marca visto bueno no aplica."""
    dueno = con_totp(crear_usuario(rol=Rol.DUENO))
    pendiente = Pedido.objects.create(
        numero=951, cliente=empresa, canal=Canal.PORTAL, estado=EstadoPedido.PENDIENTE_REVISION
    )
    hitos = {h.clave: h for h in linea_de_tiempo(pendiente, dueno)}
    assert hitos["registro"].estado == "completado"
    assert hitos["evaluacion"].estado == "pendiente"
    assert "Dueño" in hitos["evaluacion"].seccion
    assert hitos["documentos"].estado == "pendiente"

    encargo = Pedido.objects.create(
        numero=952, cliente=empresa, canal=Canal.TIENDA, estado=EstadoPedido.CONFIRMADO
    )
    hitos_tienda = {h.clave: h for h in linea_de_tiempo(encargo, dueno)}
    assert hitos_tienda["visto_bueno"].estado == "no_aplica"


def test_exportacion_pdf_y_respaldo_imprimible(client, crear_usuario, con_totp, empresa, variante):
    """CA-109.6: ?formato=pdf entrega application/pdf o vista imprimible con no-store."""
    datos = _pedido_completo(crear_usuario, con_totp, empresa, variante)
    client.force_login(datos["dueno"])
    url = reverse("ventas:trazabilidad", args=[datos["pedido"].numero]) + "?formato=pdf"

    with patch("apps.flujo.views.generar_pdf", return_value=b"%PDF-1.4 prueba"):
        respuesta_pdf = client.get(url)
    assert respuesta_pdf.status_code == 200
    assert respuesta_pdf["Content-Type"] == "application/pdf"
    assert 'filename="trazabilidad-pedido-950.pdf"' in respuesta_pdf["Content-Disposition"]
    assert "no-store" in respuesta_pdf["Cache-Control"]
    assert respuesta_pdf.content.startswith(b"%PDF-1.4")

    with patch("apps.flujo.views.generar_pdf", return_value=None):
        respuesta_html = client.get(url)
    assert respuesta_html.status_code == 200
    assert "Trazabilidad del Pedido N° 950" in respuesta_html.content.decode()
    assert "no-store" in respuesta_html["Cache-Control"]


def test_rendimiento_y_consultas_constantes_con_50_eventos(
    client, crear_usuario, con_totp, empresa, variante
):
    """T16.5: con 50 eventos en el pedido, sin N+1 y p95 menor a 1 s."""
    datos = _pedido_completo(crear_usuario, con_totp, empresa, variante)
    pedido = datos["pedido"]
    dueno = datos["dueno"]
    operario = datos["operario"]
    estacion = datos["estacion"]
    lote = datos["lote"]

    for idx in range(25):
        registrar(dueno, "actualizar_seguimiento", pedido, f"Evento {idx}")
        RegistroAvance.objects.create(
            lote=lote,
            estacion=estacion,
            usuario=operario,
            tipo=TipoAvance.TERMINO,
            cantidad=1,
            clave_cliente=uuid4(),
            ocurrido_en=timezone.now(),
        )

    client.force_login(dueno)
    url = reverse("ventas:trazabilidad", args=[pedido.numero])
    with CaptureQueriesContext(connection) as consultas:
        assert client.get(url).status_code == 200
    assert len(consultas) <= 15

    tiempos = []
    for _ in range(20):
        t0 = time.perf_counter()
        assert client.get(url).status_code == 200
        tiempos.append(time.perf_counter() - t0)
    tiempos.sort()
    p95 = tiempos[int(len(tiempos) * 0.95)]
    assert p95 < 1.0, f"p95 demasiado alto: {p95:.3f}s"
