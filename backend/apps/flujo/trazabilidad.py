"""Línea de tiempo de un pedido desde la bitácora y registros existentes (HU-109)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from django.db.models import Q
from django.urls import reverse

from apps.catalogo.services import pesos
from apps.cuentas.models import Bitacora, Rol
from apps.facturacion.models import DocumentoTributario
from apps.produccion.models import OrdenTrabajo, RegistroAvance, TipoAvance
from apps.ventas.models import Canal, Despacho, EstadoDespacho, Pedido

from .bandejas import roles_sin_responsable


@dataclass(frozen=True)
class Hito:
    """Una etapa o evento en el recorrido de punta a punta de un pedido (CA-109.1 a 109.5)."""

    clave: str
    etapa: str
    seccion: str
    estado: str  # "completado", "pendiente", "no_aplica"
    responsable: str = ""
    rol_activo: str = ""
    ocurrido_en: datetime | None = None
    detalle: str = ""
    referencia: str = ""
    enlace: str = ""


def _nombre_usuario(usuario: Any) -> str:
    if usuario is None:
        return ""
    return str(usuario.nombre or usuario.correo)


def _etiqueta_rol(codigo: str) -> str:
    if not codigo:
        return ""
    try:
        return str(Rol(codigo).label)
    except ValueError:
        return codigo


def _seccion_pendiente(rol: Rol, vacios: set[Rol]) -> str:
    if rol in vacios:
        return f"{rol.label} (atiende {Rol.DUENO.label})"
    return str(rol.label)


def _url_si_puede(usuario: Any, permiso: str, nombre: str, *args: Any) -> str:
    return reverse(nombre, args=args) if usuario.has_perm(permiso) else ""


def linea_de_tiempo(pedido: Pedido, usuario: Any) -> list[Hito]:
    """Construye la línea de tiempo ordenada de un pedido sin copias aparte ni N+1 (CA-109.3)."""
    ver_importes = bool(usuario.has_perm("ventas.ver_importes"))
    vacios = set(roles_sin_responsable())

    orden = (
        OrdenTrabajo.objects.filter(pedido_id=pedido.pk)
        .select_related("creada_por")
        .prefetch_related("lotes")
        .first()
    )
    lotes = list(orden.lotes.all()) if orden is not None else []
    lote_ids = [lote.pk for lote in lotes]

    despachos = list(
        Despacho.objects.filter(pedido_id=pedido.pk)
        .select_related("creado_por")
        .order_by("fecha", "pk")
    )
    despacho_ids = [d.pk for d in despachos]

    documentos: list[DocumentoTributario] = []
    if despacho_ids:
        documentos = list(
            DocumentoTributario.objects.filter(
                Q(despacho_id__in=despacho_ids)
                | Q(despachos_facturados__despacho_id__in=despacho_ids)
            )
            .distinct()
            .order_by("fecha_emision", "pk")
        )
    documento_ids = [doc.pk for doc in documentos]

    avances: list[RegistroAvance] = []
    if lote_ids:
        avances = list(
            RegistroAvance.objects.filter(lote_id__in=lote_ids)
            .select_related("estacion", "usuario")
            .order_by("estacion__orden", "ocurrido_en", "pk")
        )

    # Una sola consulta a la bitácora para el pedido y todas sus entidades relacionadas.
    filtro_bitacora = Q(entidad="ventas.pedido", entidad_id=pedido.pk)
    if orden is not None:
        filtro_bitacora |= Q(entidad="produccion.ordentrabajo", entidad_id=orden.pk)
    if lote_ids:
        filtro_bitacora |= Q(entidad="produccion.lote", entidad_id__in=lote_ids)
    if despacho_ids:
        filtro_bitacora |= Q(entidad="ventas.despacho", entidad_id__in=despacho_ids)
    if documento_ids:
        filtro_bitacora |= Q(
            entidad="facturacion.documentotributario", entidad_id__in=documento_ids
        )

    entradas = list(
        Bitacora.objects.filter(filtro_bitacora)
        .select_related("usuario")
        .order_by("creado_en", "pk")
    )
    por_accion: dict[str, list[Bitacora]] = defaultdict(list)
    for entrada in entradas:
        por_accion[entrada.accion].append(entrada)

    def _primera(*acciones: str) -> Bitacora | None:
        coincidencias = [e for accion in acciones for e in por_accion.get(accion, ())]
        if not coincidencias:
            return None
        return min(coincidencias, key=lambda fila: (fila.creado_en, fila.pk))

    def _ultima(*acciones: str) -> Bitacora | None:
        coincidencias = [e for accion in acciones for e in por_accion.get(accion, ())]
        if not coincidencias:
            return None
        return max(coincidencias, key=lambda fila: (fila.creado_en, fila.pk))

    url_pedido = _url_si_puede(usuario, "ventas.ver_bandeja", "ventas:detalle", pedido.numero)
    url_despachos = _url_si_puede(
        usuario, "ventas.registrar_despacho", "ventas:despachos", pedido.numero
    )
    url_documentos = _url_si_puede(
        usuario, "facturacion.gestionar_documentos", "ventas:documentos", pedido.numero
    )
    url_orden = (
        _url_si_puede(usuario, "produccion.ver_ordenes", "produccion:detalle", orden.numero)
        if orden is not None
        else ""
    )
    url_bodega = _url_si_puede(usuario, "compras.tramitar_orden", "disponibilidad_materiales")
    url_recepciones = _url_si_puede(usuario, "produccion.recibir_lote", "recepciones_bodega")

    hitos: list[Hito] = []

    # 1. Registro
    reg = _primera("registrar_pedido", "solicitar_pedido", "crear_encargo_tienda")
    hitos.append(
        Hito(
            clave="registro",
            etapa="Registro del pedido",
            seccion=Rol.JEFE_COMERCIAL.label,
            estado="completado",
            responsable=_nombre_usuario(reg.usuario if reg else pedido.creado_por),
            rol_activo=_etiqueta_rol(reg.rol) if reg else "",
            ocurrido_en=reg.creado_en if reg else pedido.creado_en,
            detalle=f"Canal {pedido.get_canal_display()}",
            referencia=f"Pedido N° {pedido.numero}",
            enlace=url_pedido,
        )
    )

    # 2. Evaluación
    ev = _ultima("evaluar_pedido")
    if ev is not None or pedido.fecha_sugerida is not None:
        detalle_ev = (
            f"Fecha sugerida {pedido.fecha_sugerida:%d-%m-%Y}"
            if pedido.fecha_sugerida
            else "Evaluación registrada"
        )
        hitos.append(
            Hito(
                clave="evaluacion",
                etapa="Evaluación",
                seccion=Rol.JEFE_COMERCIAL.label,
                estado="completado",
                responsable=_nombre_usuario(ev.usuario) if ev else "",
                rol_activo=_etiqueta_rol(ev.rol) if ev else "",
                ocurrido_en=ev.creado_en if ev else None,
                detalle=detalle_ev,
                referencia=f"Pedido N° {pedido.numero}",
                enlace=url_pedido,
            )
        )
    elif pedido.canal == Canal.TIENDA:
        hitos.append(
            Hito(
                clave="evaluacion",
                etapa="Evaluación",
                seccion=Rol.JEFE_COMERCIAL.label,
                estado="no_aplica",
                detalle="Encargo de tienda con plazo calculado al comprar",
            )
        )
    else:
        hitos.append(
            Hito(
                clave="evaluacion",
                etapa="Evaluación",
                seccion=_seccion_pendiente(Rol.JEFE_COMERCIAL, vacios),
                estado="pendiente",
                detalle="Pendiente de evaluación comercial",
            )
        )

    # 3. Visto bueno de bodega
    vb = _ultima("dar_visto_bueno_materiales", "informar_faltante_materiales")
    if pedido.canal == Canal.TIENDA:
        hitos.append(
            Hito(
                clave="visto_bueno",
                etapa="Visto bueno de bodega",
                seccion=Rol.JEFE_BODEGA.label,
                estado="no_aplica",
                detalle="No aplica: encargo de tienda reserva al pagar",
            )
        )
    elif vb is not None:
        es_ok = vb.accion == "dar_visto_bueno_materiales"
        hitos.append(
            Hito(
                clave="visto_bueno",
                etapa="Visto bueno de bodega",
                seccion=Rol.JEFE_BODEGA.label,
                estado="completado" if es_ok else "pendiente",
                responsable=_nombre_usuario(vb.usuario),
                rol_activo=_etiqueta_rol(vb.rol),
                ocurrido_en=vb.creado_en,
                detalle=(
                    "Materiales conformes"
                    if es_ok
                    else f"Faltante informado: {vb.motivo or 'requiere reposición'}"
                ),
                referencia=f"Pedido N° {pedido.numero}",
                enlace=url_bodega,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="visto_bueno",
                etapa="Visto bueno de bodega",
                seccion=_seccion_pendiente(Rol.JEFE_BODEGA, vacios),
                estado="pendiente",
                detalle="Pendiente de revisión de materiales en bodega",
                enlace=url_bodega,
            )
        )

    # 4. Aprobación
    ap = _ultima("aprobar_pedido", "aprobar_sin_visto_bueno")
    if ap is not None or pedido.aprobado_por_id is not None:
        detalle_ap = (
            "Aprobado por excepción sin visto bueno de bodega"
            if ap is not None and ap.accion == "aprobar_sin_visto_bueno"
            else (
                f"Fecha comprometida {pedido.fecha_comprometida:%d-%m-%Y}"
                if pedido.fecha_comprometida
                else "Pedido aprobado"
            )
        )
        hitos.append(
            Hito(
                clave="aprobacion",
                etapa="Aprobación",
                seccion=Rol.DUENO.label,
                estado="completado",
                responsable=_nombre_usuario(ap.usuario if ap else pedido.aprobado_por),
                rol_activo=_etiqueta_rol(ap.rol) if ap else "",
                ocurrido_en=ap.creado_en if ap else None,
                detalle=detalle_ap,
                referencia=f"Pedido N° {pedido.numero}",
                enlace=url_pedido,
            )
        )
    elif pedido.canal == Canal.TIENDA:
        hitos.append(
            Hito(
                clave="aprobacion",
                etapa="Aprobación",
                seccion=Rol.DUENO.label,
                estado="no_aplica",
                detalle="Encargo de tienda confirmado mediante pago",
            )
        )
    else:
        hitos.append(
            Hito(
                clave="aprobacion",
                etapa="Aprobación",
                seccion=Rol.DUENO.label,
                estado="pendiente",
                detalle="Pendiente de aprobación del dueño",
            )
        )

    # 5. Confirmación del cliente
    conf = _ultima("confirmar_propuesta", "autorizar_pago_webpay")
    if conf is not None:
        hitos.append(
            Hito(
                clave="confirmacion",
                etapa="Confirmación del cliente",
                seccion=Rol.JEFE_COMERCIAL.label,
                estado="completado",
                responsable=_nombre_usuario(conf.usuario),
                rol_activo=_etiqueta_rol(conf.rol),
                ocurrido_en=conf.creado_en,
                detalle=(
                    "Pago Webpay autorizado"
                    if conf.accion == "autorizar_pago_webpay"
                    else "Propuesta aceptada por el cliente"
                ),
                referencia=f"Pedido N° {pedido.numero}",
                enlace=url_pedido,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="confirmacion",
                etapa="Confirmación del cliente",
                seccion=_seccion_pendiente(Rol.JEFE_COMERCIAL, vacios),
                estado="pendiente",
                detalle="Pendiente de confirmación del cliente",
            )
        )

    # 6. Órdenes de trabajo
    ot_bit = _ultima("generar_orden_trabajo", "generar_orden_sin_reserva")
    if orden is not None:
        detalle_ot = f"{len(lotes)} lote(s) · estado {orden.get_estado_display()}"
        if ot_bit is not None and ot_bit.accion == "generar_orden_sin_reserva":
            detalle_ot = f"{detalle_ot} · excepción sin reserva completa"
        hitos.append(
            Hito(
                clave="ordenes",
                etapa="Órdenes de trabajo",
                seccion=Rol.JEFE_PRODUCCION.label,
                estado="completado",
                responsable=_nombre_usuario(ot_bit.usuario if ot_bit else orden.creada_por),
                rol_activo=_etiqueta_rol(ot_bit.rol) if ot_bit else "",
                ocurrido_en=ot_bit.creado_en if ot_bit else orden.creada_en,
                detalle=detalle_ot,
                referencia=f"Orden N° {orden.numero}",
                enlace=url_orden,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="ordenes",
                etapa="Órdenes de trabajo",
                seccion=_seccion_pendiente(Rol.JEFE_PRODUCCION, vacios),
                estado="pendiente",
                detalle="Pendiente de generación de orden de trabajo",
            )
        )

    # 7. Avances (resumen por estación desde RegistroAvance)
    if avances:
        por_estacion: dict[str, dict[str, Any]] = {}
        for av in avances:
            nombre = av.estacion.nombre
            resumen = por_estacion.setdefault(
                nombre,
                {"inicio": 0, "termino": 0, "ultimo": av.ocurrido_en, "usuario": av.usuario},
            )
            if av.tipo == TipoAvance.INICIO:
                resumen["inicio"] += av.cantidad
            else:
                resumen["termino"] += av.cantidad
            if av.ocurrido_en >= resumen["ultimo"]:
                resumen["ultimo"] = av.ocurrido_en
                resumen["usuario"] = av.usuario
        partes = [
            f"{nombre}: {datos['termino']} terminadas ({datos['inicio']} iniciadas)"
            for nombre, datos in por_estacion.items()
        ]
        ultimo_av = avances[-1]
        hitos.append(
            Hito(
                clave="avances",
                etapa="Avances en taller",
                seccion=Rol.OPERARIO.label,
                estado="completado",
                responsable=_nombre_usuario(ultimo_av.usuario),
                rol_activo=Rol.OPERARIO.label,
                ocurrido_en=ultimo_av.ocurrido_en,
                detalle=" · ".join(partes),
                referencia=f"Orden N° {orden.numero}" if orden else "",
                enlace=url_orden,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="avances",
                etapa="Avances en taller",
                seccion=Rol.OPERARIO.label,
                estado="pendiente",
                detalle="Sin avances registrados en estaciones",
                enlace=url_orden,
            )
        )

    # 8. Recepción de terminados en bodega
    rec = _ultima("recibir_lote")
    if rec is not None:
        hitos.append(
            Hito(
                clave="recepcion",
                etapa="Recepción de terminados",
                seccion=Rol.JEFE_BODEGA.label,
                estado="completado",
                responsable=_nombre_usuario(rec.usuario),
                rol_activo=_etiqueta_rol(rec.rol),
                ocurrido_en=rec.creado_en,
                detalle=rec.motivo or "Recepción conforme registrada en bodega",
                referencia=f"Orden N° {orden.numero}" if orden else f"Pedido N° {pedido.numero}",
                enlace=url_recepciones,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="recepcion",
                etapa="Recepción de terminados",
                seccion=_seccion_pendiente(Rol.JEFE_BODEGA, vacios),
                estado="pendiente",
                detalle="Pendiente de recepción conforme en bodega",
                enlace=url_recepciones,
            )
        )

    # 9. Despachos
    desp_bit = _ultima("registrar_despacho")
    if despachos:
        ultimo_d = despachos[-1]
        hitos.append(
            Hito(
                clave="despachos",
                etapa="Despachos",
                seccion=Rol.JEFE_COMERCIAL.label,
                estado="completado",
                responsable=_nombre_usuario(desp_bit.usuario if desp_bit else ultimo_d.creado_por),
                rol_activo=_etiqueta_rol(desp_bit.rol) if desp_bit else "",
                ocurrido_en=desp_bit.creado_en if desp_bit else None,
                detalle=f"{len(despachos)} despacho(s) · último vía {ultimo_d.get_medio_display()}",
                referencia=f"Despacho #{ultimo_d.pk}",
                enlace=url_despachos,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="despachos",
                etapa="Despachos",
                seccion=_seccion_pendiente(Rol.JEFE_COMERCIAL, vacios),
                estado="pendiente",
                detalle="Pendiente de despacho",
                enlace=url_despachos,
            )
        )

    # 10. Entrega
    entregados = [d for d in despachos if d.estado == EstadoDespacho.ENTREGADO]
    ent_bit = _ultima("resolver_despacho")
    if entregados:
        ultimo_ent = entregados[-1]
        hitos.append(
            Hito(
                clave="entrega",
                etapa="Entrega",
                seccion=Rol.JEFE_COMERCIAL.label,
                estado="completado",
                responsable=_nombre_usuario(ent_bit.usuario) if ent_bit else "",
                rol_activo=_etiqueta_rol(ent_bit.rol) if ent_bit else "",
                ocurrido_en=ultimo_ent.resuelto_en or (ent_bit.creado_en if ent_bit else None),
                detalle=f"{len(entregados)} de {len(despachos)} despacho(s) entregado(s)",
                referencia=f"Despacho #{ultimo_ent.pk}",
                enlace=url_despachos,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="entrega",
                etapa="Entrega",
                seccion=_seccion_pendiente(Rol.JEFE_COMERCIAL, vacios),
                estado="pendiente",
                detalle="Pendiente de confirmación de entrega",
                enlace=url_despachos,
            )
        )

    # 11. Documentos tributarios (importes solo con ventas.ver_importes, CA-109.4)
    doc_bit = _ultima("solicitar_documento", "solicitar_factura_periodo", "emitir_documento")
    if documentos:
        resumenes = []
        for doc in documentos:
            etiqueta = f"{doc.get_tipo_display()}"
            if doc.folio:
                etiqueta += f" N° {doc.folio}"
            etiqueta += f" ({doc.get_estado_display()})"
            if ver_importes:
                etiqueta += f" · {pesos(Decimal(doc.total))}"
            resumenes.append(etiqueta)
        hitos.append(
            Hito(
                clave="documentos",
                etapa="Documentos tributarios",
                seccion=Rol.FINANZAS.label,
                estado="completado",
                responsable=_nombre_usuario(doc_bit.usuario) if doc_bit else "",
                rol_activo=_etiqueta_rol(doc_bit.rol) if doc_bit else "",
                ocurrido_en=doc_bit.creado_en if doc_bit else None,
                detalle=" · ".join(resumenes),
                referencia=f"{len(documentos)} documento(s)",
                enlace=url_documentos,
            )
        )
    else:
        hitos.append(
            Hito(
                clave="documentos",
                etapa="Documentos tributarios",
                seccion=_seccion_pendiente(Rol.FINANZAS, vacios),
                estado="pendiente",
                detalle="Pendiente de emisión tributaria",
                enlace=url_documentos,
            )
        )

    return hitos
