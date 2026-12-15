"""Defectos en proceso y mermas medidas, con reversión atómica ante fallos."""

from decimal import Decimal
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.catalogo.models import Material
from apps.catalogo.services import recetas_activas
from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.inventario.movimientos import registrar_merma_taller
from apps.planificacion.models import Estacion
from apps.ventas.models import Pedido

from .avances import ESTADOS_CON_AVANCE, actualizar_estado_lote, puede_operar_estacion, saldos_lote
from .models import Defecto, EstadoProduccion, Lote, ResolucionDefecto


def materiales_para_merma(lote: Lote) -> list[str]:
    variante_id = lote.linea_pedido.variante_id
    return [c.material for c in recetas_activas([variante_id]).get(variante_id, [])]


@transaction.atomic
def registrar_defecto(
    *,
    usuario: Usuario,
    codigo: UUID,
    estacion_id: int,
    causa: str,
    cantidad: int,
    resolucion: str,
    clave: UUID,
    material_id: int | None = None,
    merma: Decimal | None = None,
) -> Defecto:
    if not usuario.has_perm("produccion.registrar_avance"):
        raise PermissionDenied
    referencia = Lote.objects.select_related("orden").get(codigo_qr=codigo)
    pedido = Pedido.objects.select_for_update().get(pk=referencia.orden.pedido_id)
    lote = Lote.objects.select_for_update().get(pk=referencia.pk)
    estaciones = list(Estacion.objects.filter(activa=True))
    estacion = next((e for e in estaciones if e.pk == estacion_id), None)
    if estacion is None or not puede_operar_estacion(usuario, estacion):
        raise PermissionDenied
    causa = causa.strip()
    existente = Defecto.objects.select_related("movimiento").filter(clave_cliente=clave).first()
    if existente is not None:
        return _validar_reintento(
            existente,
            lote,
            estacion,
            usuario,
            causa,
            cantidad,
            resolucion,
            material_id,
            merma,
        )
    if pedido.estado not in ESTADOS_CON_AVANCE or lote.estado != EstadoProduccion.EN_CURSO:
        raise ValidationError("El lote debe estar en proceso para registrar un defecto.")
    saldo = next(fila for fila in saldos_lote(lote, estaciones) if fila.estacion == estacion)
    if not 1 <= cantidad <= saldo.en_curso:
        raise ValidationError(f"Hay {saldo.en_curso} correas en proceso en esta estación.")
    if not causa or len(causa) > 50 or resolucion not in ResolucionDefecto.values:
        raise ValidationError("Indica una causa y una resolución válidas.")
    if (material_id is None) != (merma is None) or (
        merma is not None and (not merma.is_finite() or merma <= 0)
    ):
        raise ValidationError("Indica el material y una cantidad de merma positiva.")
    # En corte, la correa descartada se lleva material aún no consumido: la merma medida es
    # obligatoria. Después del corte ese material ya se consumió al terminar el corte y el
    # recorte consume material nuevo, así que la merma es opcional y solo por pérdida extra.
    corte_id = lote.orden.estacion_corte_id or estaciones[0].pk
    if (
        resolucion == ResolucionDefecto.DESCARTAR
        and material_id is None
        and estacion.pk == corte_id
    ):
        raise ValidationError(
            "Para descartar en corte, registra el material perdido y su cantidad medida."
        )
    if (
        material_id is not None
        and not Material.objects.filter(
            pk=material_id, codigo__in=materiales_para_merma(lote)
        ).exists()
    ):
        raise ValidationError(
            "El material indicado debe pertenecer a la lista vigente de la variante."
        )
    defecto, creado = Defecto.objects.get_or_create(
        clave_cliente=clave,
        defaults={
            "lote": lote,
            "estacion": estacion,
            "usuario": usuario,
            "causa": causa,
            "cantidad": cantidad,
            "resolucion": resolucion,
        },
    )
    if not creado:
        return _validar_reintento(
            defecto,
            lote,
            estacion,
            usuario,
            causa,
            cantidad,
            resolucion,
            material_id,
            merma,
        )
    # Un descarte no libera la reserva ni cambia lo que el lote debe completar: las correas
    # descartadas vuelven a quedar por cortar en la primera estación (`calcular_saldos`) y su
    # recorte consume material como cualquier término de corte. La merma medida registra la
    # pérdida real.
    if material_id is not None and merma is not None:
        defecto.movimiento = registrar_merma_taller(
            usuario=usuario,
            material_id=material_id,
            cantidad=merma,
            defecto_id=defecto.pk,
            motivo=f"Merma de taller: {causa}",
            clave_defecto=clave,
            pedido_id=pedido.pk,
        )
        defecto.save(update_fields=["movimiento"])
    actualizar_estado_lote(lote, pedido, estaciones)
    registrar(usuario, "registrar_defecto", defecto, f"{causa} · {resolucion} · {cantidad} correas")
    return defecto


def _validar_reintento(
    defecto: Defecto,
    lote: Lote,
    estacion: Estacion,
    usuario: Usuario,
    causa: str,
    cantidad: int,
    resolucion: str,
    material_id: int | None,
    merma: Decimal | None,
) -> Defecto:
    movimiento = defecto.movimiento
    datos = (
        defecto.lote_id,
        defecto.estacion_id,
        defecto.usuario_id,
        defecto.causa,
        defecto.cantidad,
        defecto.resolucion,
        movimiento.material_id if movimiento else None,
        -movimiento.cantidad if movimiento else None,
    )
    if datos != (lote.pk, estacion.pk, usuario.pk, causa, cantidad, resolucion, material_id, merma):
        raise ValidationError("La clave de defecto ya pertenece a otra operación.")
    return defecto
