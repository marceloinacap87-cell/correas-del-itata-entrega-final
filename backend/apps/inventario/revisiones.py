"""Visto bueno de materiales e informe de faltante de Bodega (HU-104)."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import LineaLista, Material, Unidad
from apps.catalogo.services import LineaMaterialPedido, MaterialesPedido, materiales_de_pedido
from apps.compras.disponibilidad import guardar_evaluacion
from apps.cuentas.models import Usuario
from apps.cuentas.services import MAX_MOTIVO, registrar
from apps.ventas.models import Canal, EstadoPedido, Pedido
from motores.materiales import Componente, necesidades

from .disponible import disponibles_reales, para_mostrar
from .models import ResultadoRevision, RevisionMateriales


def _formatear_cantidad(valor: Decimal, unidad: str) -> str:
    if unidad == Unidad.PIEL:
        return f"{valor:.2f}".replace(".", ",")
    normalizado = valor.normalize()
    es_decimal = normalizado != normalizado.to_integral()
    texto = f"{normalizado:f}" if es_decimal else f"{int(normalizado)}"
    return texto.replace(".", ",")


def revision_vigente(pedido: Pedido) -> RevisionMateriales | None:
    """Devuelve la última revisión activa (no invalidada) del pedido."""
    return (
        RevisionMateriales.objects.filter(pedido=pedido, invalidada_en__isnull=True)
        .select_related("usuario", "evaluacion")
        .order_by("-creada_en", "-pk")
        .first()
    )


def _sigue_vigente_con_saldos(
    revision: RevisionMateriales | None,
    por_codigo: dict[str, Material],
    reales: dict[int, Decimal],
) -> bool:
    if (
        revision is None
        or revision.invalidada_en is not None
        or revision.resultado != ResultadoRevision.VISTO_BUENO
        or not revision.detalle
    ):
        return False
    for fila in revision.detalle:
        codigo = str(fila.get("codigo", ""))
        material = por_codigo.get(codigo)
        if material is None:
            return False
        necesario = Decimal(str(fila.get("necesario", "0")))
        disponible = para_mostrar(reales.get(material.pk, Decimal(0)))
        if disponible < necesario:
            return False
    return True


def sigue_vigente(revision: RevisionMateriales | None) -> bool:
    """Comprueba que el disponible actual siga cubriendo lo necesario del detalle (CA-104.5)."""
    if (
        revision is None
        or revision.invalidada_en is not None
        or revision.resultado != ResultadoRevision.VISTO_BUENO
        or not revision.detalle
    ):
        return False
    codigos = [str(fila["codigo"]) for fila in revision.detalle if "codigo" in fila]
    if not codigos:
        return False
    materiales = Material.objects.in_bulk(codigos, field_name="codigo")
    reales = disponibles_reales(materiales.values())
    return _sigue_vigente_con_saldos(revision, materiales, reales)


def resumen_por_revisar_bodega(
    pedidos: Iterable[Pedido],
) -> list[tuple[Pedido, RevisionMateriales | None, str]]:
    """Filtra en lote los pedidos evaluados sin visto bueno vigente y resume materiales (CA-104.1).

    Ejecuta un número constante de consultas sin importar cuántos pedidos evaluados existan.
    """
    lista_pedidos = list(pedidos)
    revisiones = {
        rev.pedido_id: rev
        for rev in RevisionMateriales.objects.filter(
            pedido__in=lista_pedidos, invalidada_en__isnull=True
        )
    }
    variantes_ids = {linea.variante_id for pedido in lista_pedidos for linea in pedido.lineas.all()}
    recetas: dict[int, list[Componente]] = {}
    for linea_lista in (
        LineaLista.objects.filter(lista__activa=True, lista__variante_id__in=variantes_ids)
        .select_related("material", "lista")
        .order_by("lista__variante_id", "material__codigo")
    ):
        recetas.setdefault(linea_lista.lista.variante_id, []).append(
            Componente(linea_lista.material.codigo, linea_lista.cantidad, linea_lista.holgura_pct)
        )
    materiales = list(Material.objects.order_by("tipo", "codigo"))
    por_codigo = {m.codigo: m for m in materiales}
    reales = disponibles_reales(materiales)

    pendientes: list[tuple[Pedido, RevisionMateriales | None, str]] = []
    for pedido in lista_pedidos:
        revision = revisiones.get(pedido.pk)
        if _sigue_vigente_con_saldos(revision, por_codigo, reales):
            continue
        pares = [
            (linea.variante_id, linea.cantidad - linea.cantidad_entregada)
            for linea in pedido.lineas.all()
            if linea.cantidad > linea.cantidad_entregada
        ]
        requerido, _ = necesidades(pares, recetas)
        partes: list[str] = []
        for material in materiales:
            if material.codigo not in requerido:
                continue
            nec = requerido[material.codigo]
            disp = para_mostrar(reales.get(material.pk, Decimal(0)))
            falt = max(nec - disp, Decimal(0))
            partes.append(
                f"{material.codigo} ({material.nombre}): "
                f"necesario {_formatear_cantidad(nec, material.unidad)}, "
                f"disponible {_formatear_cantidad(disp, material.unidad)}, "
                f"faltante {_formatear_cantidad(falt, material.unidad)}"
            )
        resumen = (
            " · ".join(partes)
            if partes
            else "Revisar disponibilidad de materiales del pedido evaluado"
        )
        if revision is not None and revision.resultado == ResultadoRevision.FALTANTE:
            fecha_txt = (
                f" (faltante informado, reposición {revision.fecha_reposicion:%d-%m-%Y})"
                if revision.fecha_reposicion
                else " (faltante informado)"
            )
            resumen = f"{resumen}{fecha_txt}"
        pendientes.append((pedido, revision, resumen))
    return pendientes


def evaluados_para_bodega() -> list[dict[str, Any]]:
    """Lista pedidos evaluados no-tienda con materiales y revisión en consultas constantes."""
    pedidos = list(
        Pedido.objects.filter(estado=EstadoPedido.EVALUADO)
        .exclude(canal=Canal.TIENDA)
        .select_related("cliente")
        .prefetch_related("lineas__variante__producto")
        .order_by("numero")
    )
    if not pedidos:
        return []
    revisiones = {
        rev.pedido_id: rev
        for rev in RevisionMateriales.objects.filter(
            pedido__in=pedidos, invalidada_en__isnull=True
        ).select_related("usuario")
    }
    variantes_ids = {linea.variante_id for pedido in pedidos for linea in pedido.lineas.all()}
    recetas: dict[int, list[Componente]] = {}
    for linea_lista in (
        LineaLista.objects.filter(lista__activa=True, lista__variante_id__in=variantes_ids)
        .select_related("material", "lista")
        .order_by("lista__variante_id", "material__codigo")
    ):
        recetas.setdefault(linea_lista.lista.variante_id, []).append(
            Componente(linea_lista.material.codigo, linea_lista.cantidad, linea_lista.holgura_pct)
        )
    materiales = list(Material.objects.order_by("tipo", "codigo"))
    por_codigo = {m.codigo: m for m in materiales}
    reales = disponibles_reales(materiales)

    salida: list[dict[str, Any]] = []
    for pedido in pedidos:
        lineas_pedido = list(pedido.lineas.all())
        pendientes = [
            (linea.variante_id, linea.cantidad - linea.cantidad_entregada)
            for linea in lineas_pedido
            if linea.cantidad > linea.cantidad_entregada
        ]
        requerido, sin_receta = necesidades(pendientes, recetas)
        filas = [
            LineaMaterialPedido(
                por_codigo[codigo], cantidad, para_mostrar(reales[por_codigo[codigo].pk])
            )
            for codigo, cantidad in requerido.items()
            if codigo in por_codigo
        ]
        filas.sort(key=lambda fila: (fila.material.tipo, fila.material.codigo))
        variantes = {linea.variante_id: linea.variante for linea in lineas_pedido}
        rev = revisiones.get(pedido.pk)
        salida.append(
            {
                "pedido": pedido,
                "materiales": MaterialesPedido(
                    lineas=filas, sin_lista=[str(variantes[clave]) for clave in sin_receta]
                ),
                "revision": rev,
                "visto_bueno_vigente": _sigue_vigente_con_saldos(rev, por_codigo, reales),
                "clave": uuid4(),
            }
        )
    return salida


def revisar_materiales(
    *,
    usuario: Usuario,
    numero: int,
    resultado: str,
    fecha_reposicion: date | None = None,
    motivo: str = "",
    clave: UUID,
) -> RevisionMateriales:
    """Registra el visto bueno o el informe de faltante de Bodega sobre un pedido evaluado."""
    if not getattr(usuario, "is_active", False) or not usuario.has_perm(
        "inventario.revisar_materiales"
    ):
        raise PermissionDenied("No tienes permiso para revisar los materiales del pedido.")
    if resultado not in ResultadoRevision.values:
        raise ValidationError("Indica si das visto bueno o informas un faltante.")

    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(numero=numero)
        existente = RevisionMateriales.objects.filter(clave=clave).first()
        if existente is not None:
            if (
                existente.pedido_id != pedido.pk
                or existente.resultado != resultado
                or existente.fecha_reposicion != fecha_reposicion
            ):
                raise ValidationError("Esta clave ya fue utilizada en otra revisión de materiales.")
            return existente

        if pedido.canal == Canal.TIENDA:
            raise ValidationError(
                "Los encargos de la tienda reservan al pagar y no requieren visto bueno de bodega."
            )
        if pedido.estado != EstadoPedido.EVALUADO:
            raise ValidationError("Solo se pueden revisar los materiales de un pedido evaluado.")

        materiales = materiales_de_pedido(pedido)
        if materiales is None or not materiales.lineas:
            raise ValidationError("El pedido no tiene materiales calculables para revisar.")
        if materiales.sin_lista:
            raise ValidationError(
                "Falta lista de materiales activa para calcular los requerimientos del pedido."
            )

        detalle: list[dict[str, Any]] = [
            {
                "material_id": fila.material.pk,
                "codigo": fila.material.codigo,
                "nombre": fila.material.nombre,
                "unidad": fila.material.unidad,
                "necesario": str(fila.requerido),
                "disponible": str(fila.disponible),
                "faltante": str(fila.faltante),
            }
            for fila in materiales.lineas
        ]

        motivo_limpio = (motivo or "").strip()[:MAX_MOTIVO]
        if resultado == ResultadoRevision.VISTO_BUENO:
            if materiales.hay_faltantes:
                raise ValidationError(
                    "No se puede dar visto bueno cuando faltan materiales disponibles."
                )
            fecha_reposicion = None
            evaluacion = None
            accion = "dar_visto_bueno_materiales"
            motivo_bitacora = motivo_limpio or "Materiales verificados en bodega."
        else:
            if fecha_reposicion is None:
                raise ValidationError(
                    "Indica la fecha estimada de reposición al informar un faltante."
                )
            if fecha_reposicion < timezone.localdate():
                raise ValidationError("La fecha estimada de reposición debe ser hoy o posterior.")
            evaluacion = guardar_evaluacion(
                usuario=usuario,
                clave=uuid5(NAMESPACE_URL, f"revision-materiales:{clave}"),
            )
            accion = "informar_faltante_materiales"
            resumen_fecha = f"Reposición estimada {fecha_reposicion:%d-%m-%Y}"
            motivo_bitacora = (
                f"{resumen_fecha}. {motivo_limpio}".strip(". ")[:MAX_MOTIVO]
                if motivo_limpio
                else resumen_fecha
            )

        RevisionMateriales.objects.filter(pedido=pedido, invalidada_en__isnull=True).update(
            invalidada_en=timezone.now()
        )

        revision = RevisionMateriales.objects.create(
            pedido=pedido,
            resultado=resultado,
            detalle=detalle,
            fecha_reposicion=fecha_reposicion,
            evaluacion=evaluacion,
            usuario=usuario,
            rol=getattr(usuario, "rol", "") or "",
            motivo=motivo_limpio,
            clave=clave,
        )
        registrar(usuario, accion, pedido, motivo=motivo_bitacora)
        return revision
