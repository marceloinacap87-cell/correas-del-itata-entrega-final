"""Pruebas de visto bueno de materiales e informe de faltante de Bodega (HU-104, T16.6 y T16.7)."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import (
    LineaLista,
    ListaMateriales,
    Material,
    TipoMaterial,
    Unidad,
)
from apps.compras.models import EvaluacionAbastecimiento, Proveedor, ProveedorMaterial
from apps.cuentas.models import Bitacora, Rol
from apps.cuentas.roles import asignar_rol, cambiar_rol_activo
from apps.flujo.bandejas import por_atender
from apps.flujo.etapas import Etapa, etapa_de
from apps.flujo.trazabilidad import linea_de_tiempo
from apps.inventario.models import Reserva, ResultadoRevision, RevisionMateriales
from apps.inventario.revisiones import (
    revisar_materiales,
    revision_vigente,
    sigue_vigente,
)
from apps.notificaciones.models import Aviso, Recepcion
from apps.notificaciones.services import procesar_pendientes
from apps.ventas.aprobaciones import aprobar_pedido, cerrar_propuesta
from apps.ventas.models import Canal, EstadoPedido, LineaPedido, Pedido

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario_revision(crear_usuario, con_totp, empresa, variante):
    dueno = con_totp(crear_usuario(rol=Rol.DUENO, nombre="Daniel Dueño"))
    bodega = crear_usuario(rol=Rol.JEFE_BODEGA, nombre="Berta Bodega")
    comercial = crear_usuario(rol=Rol.JEFE_COMERCIAL, nombre="Camila Comercial")

    cuero = Material.objects.create(
        codigo="CU-104",
        nombre="Cuero HU104",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=Decimal("10.00"),
    )
    hebilla = Material.objects.create(
        codigo="HE-104",
        nombre="Hebilla HU104",
        tipo=TipoMaterial.HEBILLA,
        unidad=Unidad.UNIDAD,
        stock_fisico=Decimal("100"),
    )
    lista = ListaMateriales.objects.create(
        variante=variante, version=1, vigente_desde=timezone.localdate()
    )
    # 50 correas * 0.10 * 1.05 (holgura 5 % RN-04) = 5.25 pieles; 50 * 1 = 50 hebillas.
    LineaLista.objects.create(
        lista=lista, material=cuero, cantidad=Decimal("0.10"), holgura_pct=Decimal("5.00")
    )
    LineaLista.objects.create(
        lista=lista, material=hebilla, cantidad=Decimal("1"), holgura_pct=Decimal("0")
    )

    proveedor = Proveedor.objects.create(nombre="Curtiembre HU104", condicion_pago="30 días")
    ProveedorMaterial.objects.create(
        proveedor=proveedor,
        material=cuero,
        plazo_dias=5,
        plazo_peak_dias=10,
        lote_minimo=Decimal("5"),
        precio_neto=Decimal("25000"),
    )

    pedido = Pedido.objects.create(
        numero=1040,
        cliente=empresa,
        creado_por=comercial,
        canal=Canal.PORTAL,
        estado=EstadoPedido.EVALUADO,
        fecha_sugerida=timezone.localdate() + timedelta(days=10),
    )
    LineaPedido.objects.create(
        pedido=pedido, variante=variante, cantidad=50, precio_neto=Decimal("12000")
    )
    return {
        "dueno": dueno,
        "bodega": bodega,
        "comercial": comercial,
        "cuero": cuero,
        "hebilla": hebilla,
        "pedido": pedido,
    }


def test_pedido_evaluado_aparece_en_bandeja_bodega_con_materiales_y_sale_tras_visto_bueno(
    client, escenario_revision
):
    """CA-104.1, CA-104.4 y CA-104.6: bandeja con desglose, visto bueno sin reservar y bitácora."""
    bodega = escenario_revision["bodega"]
    pedido = escenario_revision["pedido"]
    cuero = escenario_revision["cuero"]

    tareas = por_atender(bodega)
    assert len(tareas) == 1
    tarea = tareas[0]
    assert tarea.etapa == Etapa.MATERIALES
    assert "Pedido N° 1040" in tarea.titulo
    assert "CU-104 (Cuero HU104): necesario 5,25, disponible 10,00, faltante 0,00" in tarea.detalle
    assert "HE-104 (Hebilla HU104): necesario 50, disponible 100, faltante 0" in tarea.detalle

    client.force_login(bodega)
    html_disp = client.get(reverse("disponibilidad_materiales")).content.decode()
    assert 'data-revision-pedido="1040"' in html_disp
    assert "CU-104" in html_disp

    clave = uuid4()
    revision = revisar_materiales(
        usuario=bodega,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        motivo="Existencias contadas en estante A",
        clave=clave,
    )
    assert revision.resultado == ResultadoRevision.VISTO_BUENO
    assert revision.rol == Rol.JEFE_BODEGA
    assert revision_vigente(pedido) == revision
    assert sigue_vigente(revision)

    # Idempotencia por clave (RN-06).
    reintento = revisar_materiales(
        usuario=bodega,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        motivo="Existencias contadas en estante A",
        clave=clave,
    )
    assert reintento.pk == revision.pk
    assert RevisionMateriales.objects.filter(pedido=pedido).count() == 1
    with pytest.raises(ValidationError, match="clave ya fue utilizada"):
        revisar_materiales(
            usuario=bodega,
            numero=pedido.numero,
            resultado=ResultadoRevision.FALTANTE,
            fecha_reposicion=timezone.localdate() + timedelta(days=5),
            clave=clave,
        )

    # CA-104.4: el visto bueno no reserva materiales.
    cuero.refresh_from_db()
    assert cuero.stock_reservado == Decimal("0")
    assert not Reserva.objects.filter(pedido=pedido).exists()

    # CA-104.6: queda en la bitácora con responsable, fecha y rol activo.
    entrada = Bitacora.objects.get(accion="dar_visto_bueno_materiales", entidad_id=pedido.pk)
    assert entrada.usuario == bodega
    assert entrada.rol == Rol.JEFE_BODEGA
    assert "Existencias contadas" in entrada.motivo

    # Sale de la bandeja de Bodega y la etapa del pedido avanza a Aprobación (Dueño).
    assert por_atender(bodega) == []
    actual = etapa_de(pedido)
    assert actual is not None
    assert (actual.etapa, actual.rol_responsable) == (Etapa.APROBACION, Rol.DUENO)


def test_faltante_crea_propuesta_de_compra_hu82_registra_reposicion_e_impide_visto_bueno(
    escenario_revision,
):
    """CA-104.2: informar faltante exige fecha de reposición y crea la evaluación HU-82."""
    bodega = escenario_revision["bodega"]
    comercial = escenario_revision["comercial"]
    dueno = escenario_revision["dueno"]
    pedido = escenario_revision["pedido"]
    cuero = escenario_revision["cuero"]

    # Reducimos stock disponible de cuero a 2.00 (< 5.25 necesario).
    cuero.stock_fisico = Decimal("2.00")
    cuero.save(update_fields=["stock_fisico"])

    # Con faltante real no se permite dar visto bueno.
    with pytest.raises(ValidationError, match="faltan materiales"):
        revisar_materiales(
            usuario=bodega,
            numero=pedido.numero,
            resultado=ResultadoRevision.VISTO_BUENO,
            clave=uuid4(),
        )

    # Informar faltante exige fecha de reposición hoy o futura.
    with pytest.raises(ValidationError, match="fecha estimada de reposición"):
        revisar_materiales(
            usuario=bodega,
            numero=pedido.numero,
            resultado=ResultadoRevision.FALTANTE,
            clave=uuid4(),
        )

    fecha_rep = timezone.localdate() + timedelta(days=7)
    clave = uuid4()
    revision = revisar_materiales(
        usuario=bodega,
        numero=pedido.numero,
        resultado=ResultadoRevision.FALTANTE,
        fecha_reposicion=fecha_rep,
        motivo="Faltan 3,25 pieles de cuero negro",
        clave=clave,
    )
    assert revision.resultado == ResultadoRevision.FALTANTE
    assert revision.fecha_reposicion == fecha_rep
    assert revision.evaluacion is not None
    assert EvaluacionAbastecimiento.objects.filter(pk=revision.evaluacion_id).exists()

    # Reintento idempotente no duplica la propuesta de compra ni la revisión.
    assert (
        revisar_materiales(
            usuario=bodega,
            numero=pedido.numero,
            resultado=ResultadoRevision.FALTANTE,
            fecha_reposicion=fecha_rep,
            clave=clave,
        ).pk
        == revision.pk
    )
    assert EvaluacionAbastecimiento.objects.count() == 1

    # Emite aviso faltante_informado a Comercial y Dueño.
    procesar_pendientes(limite=20)
    aviso = Aviso.objects.get(tipo="faltante_informado", pedido=pedido)
    assert Recepcion.objects.for_user(comercial).filter(aviso=aviso).exists()
    assert Recepcion.objects.for_user(dueno).filter(aviso=aviso).exists()

    # Si luego entra stock y Bodega da visto bueno, la anterior queda invalidada sin borrarse.
    cuero.stock_fisico = Decimal("10.00")
    cuero.save(update_fields=["stock_fisico"])
    nueva = revisar_materiales(
        usuario=bodega,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        motivo="Reposición recibida",
        clave=uuid4(),
    )
    revision.refresh_from_db()
    assert revision.invalidada_en is not None
    assert RevisionMateriales.objects.filter(pedido=pedido).count() == 2
    assert revision_vigente(pedido) == nueva


def test_aprobacion_exige_visto_bueno_o_excepcion_del_dueno_con_motivo(client, escenario_revision):
    """CA-104.3 y CA-104.4: sin visto bueno rechaza; con excepción y motivo audita y reserva."""
    dueno = escenario_revision["dueno"]
    pedido = escenario_revision["pedido"]
    cuero = escenario_revision["cuero"]

    # Sin visto bueno ni excepción -> error.
    with pytest.raises(ValidationError, match="visto bueno de Bodega"):
        aprobar_pedido(
            usuario=dueno,
            numero=pedido.numero,
            fecha=pedido.fecha_sugerida,
        )

    # Con excepción pero sin motivo -> error.
    with pytest.raises(ValidationError, match="motivo para aprobar"):
        aprobar_pedido(
            usuario=dueno,
            numero=pedido.numero,
            fecha=pedido.fecha_sugerida,
            sin_visto_bueno=True,
            motivo="   ",
        )
    pedido.refresh_from_db()
    assert pedido.estado == EstadoPedido.EVALUADO
    assert not Reserva.objects.filter(pedido=pedido).exists()

    # Desde la vista POST con excepción y motivo -> aprueba, reserva y audita la excepción.
    client.force_login(dueno)
    client.post(
        reverse("ventas:decidir_propuesta", args=[pedido.numero]),
        {
            "accion": "aprobar",
            "fecha": pedido.fecha_sugerida.isoformat(),
            "sin_visto_bueno": "true",
            "motivo": "Cliente prioritario; stock verificado por el dueño",
        },
    )
    pedido.refresh_from_db()
    cuero.refresh_from_db()
    assert pedido.estado == EstadoPedido.APROBADO
    assert cuero.stock_reservado == Decimal("5.25")
    entrada = Bitacora.objects.get(accion="aprobar_sin_visto_bueno", entidad_id=pedido.pk)
    assert entrada.usuario == dueno
    assert entrada.rol == Rol.DUENO
    assert "Cliente prioritario" in entrada.motivo

    # La trazabilidad refleja la aprobación por excepción.
    hitos = {h.clave: h for h in linea_de_tiempo(pedido, dueno)}
    assert "excepción sin visto bueno" in hitos["aprobacion"].detalle

    # CA-104.4: cerrar la propuesta libera los materiales reservados.
    cerrar_propuesta(
        usuario=dueno,
        numero=pedido.numero,
        motivo="Cliente posterga compra",
        estado=EstadoPedido.RECHAZADO,
    )
    cuero.refresh_from_db()
    assert cuero.stock_reservado == Decimal("0")


def test_baja_de_disponible_tras_visto_bueno_invalida_avisa_a_bodega_y_pide_nuevo_visto_bueno(
    escenario_revision,
):
    """CA-104.5: si entre el visto bueno y la aprobación baja el stock, avisa a Bodega y rechaza."""
    dueno = escenario_revision["dueno"]
    bodega = escenario_revision["bodega"]
    pedido = escenario_revision["pedido"]
    cuero = escenario_revision["cuero"]

    revision = revisar_materiales(
        usuario=bodega,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=uuid4(),
    )
    assert sigue_vigente(revision)

    # Otra operación reduce el disponible bajo las 5,25 pieles necesarias.
    cuero.stock_fisico = Decimal("4.00")
    cuero.save(update_fields=["stock_fisico"])
    assert not sigue_vigente(revision)

    with pytest.raises(ValidationError, match="nuevo visto bueno"):
        aprobar_pedido(
            usuario=dueno,
            numero=pedido.numero,
            fecha=pedido.fecha_sugerida,
        )

    pedido.refresh_from_db()
    revision.refresh_from_db()
    assert pedido.estado == EstadoPedido.EVALUADO
    assert revision.invalidada_en is not None
    assert revision_vigente(pedido) is None

    procesar_pendientes(limite=20)
    aviso = Aviso.objects.filter(tipo="materiales_por_revisar", pedido=pedido).first()
    assert aviso is not None
    assert Recepcion.objects.for_user(bodega).filter(aviso=aviso).exists()
    # El pedido vuelve a aparecer en la bandeja de Bodega.
    assert any(t.etapa == Etapa.MATERIALES for t in por_atender(bodega))


def test_encargo_de_tienda_no_requiere_visto_bueno_y_permisos_por_rol(
    client, escenario_revision, crear_usuario
):
    """CA-104.0 y permisos: tienda queda fuera y roles no autorizados reciben 403."""
    bodega = escenario_revision["bodega"]
    comercial = escenario_revision["comercial"]
    dueno = escenario_revision["dueno"]
    pedido = escenario_revision["pedido"]

    # Jefe comercial no puede revisar materiales en bodega.
    with pytest.raises(PermissionDenied):
        revisar_materiales(
            usuario=comercial,
            numero=pedido.numero,
            resultado=ResultadoRevision.VISTO_BUENO,
            clave=uuid4(),
        )
    client.force_login(comercial)
    assert (
        client.post(
            reverse("revisar_materiales_pedido", args=[pedido.numero]),
            {"resultado": ResultadoRevision.VISTO_BUENO, "clave": str(uuid4())},
        ).status_code
        == 403
    )

    # Cuenta con dos roles (Comercial + Bodega) solo puede revisar cuando su rol activo es Bodega.
    asignar_rol(dueno, comercial, Rol.JEFE_BODEGA, "Apoyo a bodega")
    comercial.refresh_from_db()
    with pytest.raises(PermissionDenied):
        revisar_materiales(
            usuario=comercial,
            numero=pedido.numero,
            resultado=ResultadoRevision.VISTO_BUENO,
            clave=uuid4(),
        )
    cambiar_rol_activo(comercial, Rol.JEFE_BODEGA)
    revision = revisar_materiales(
        usuario=comercial,
        numero=pedido.numero,
        resultado=ResultadoRevision.VISTO_BUENO,
        clave=uuid4(),
    )
    assert revision.rol == Rol.JEFE_BODEGA

    # Encargo de tienda (CA-104.0): no pasa por visto bueno de bodega.
    encargo = Pedido.objects.create(
        numero=1049,
        cliente=pedido.cliente,
        canal=Canal.TIENDA,
        estado=EstadoPedido.EVALUADO,
        fecha_sugerida=timezone.localdate() + timedelta(days=5),
    )
    LineaPedido.objects.create(
        pedido=encargo,
        variante=pedido.lineas.get().variante,
        cantidad=2,
        precio_neto=Decimal("12000"),
    )
    with pytest.raises(ValidationError, match="tienda"):
        revisar_materiales(
            usuario=bodega,
            numero=encargo.numero,
            resultado=ResultadoRevision.VISTO_BUENO,
            clave=uuid4(),
        )
    # Y si un encargo de tienda llegara a aprobar_pedido, no exige visto bueno.
    aprobar_pedido(usuario=dueno, numero=encargo.numero, fecha=encargo.fecha_sugerida)
    encargo.refresh_from_db()
    assert encargo.estado == EstadoPedido.APROBADO


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("restaurar_migraciones")
def test_migracion_0011_revisionmateriales_es_reversible():
    """Verifica que la migración inventario.0011_revisionmateriales sea reversible."""
    executor = MigrationExecutor(connection)
    app = "inventario"
    anterior = [(app, "0010_conteo_cortado_sin_existencia")]
    actual = [(app, "0011_revisionmateriales")]

    executor.migrate(anterior)
    tablas_antes = set(connection.introspection.table_names())
    assert "inventario_revisionmateriales" not in tablas_antes

    executor = MigrationExecutor(connection)
    executor.migrate(actual)
    tablas_despues = set(connection.introspection.table_names())
    assert "inventario_revisionmateriales" in tablas_despues
