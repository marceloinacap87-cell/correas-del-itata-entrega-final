"""Catálogo público y carro de encargos de consumidores (HU-43)."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django import forms
from django.contrib import messages
from django.core.validators import MaxValueValidator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.catalogo.catalogo_web import variantes_en_linea
from apps.catalogo.models import FotoProducto
from apps.catalogo.services import con_iva, pesos, precios_vigentes, total_consumidor
from apps.facturacion.models import EstadoPago
from apps.inventario.productos_terminados import disponible_pt_por_variantes
from apps.portal import carro
from apps.portal.forms import ActualizarCarroForm
from apps.ventas.services import PLAZO_CONSUMIDOR, primera_semana_consumidor

from .checkout import PLAZO_DESPACHO_STOCK, SESION_CHECKOUT, mensaje_tope, tope_por_encargo
from .models import EncargoTienda, ParametrosTienda

CLAVE_SESION = "carro_tienda"


class AgregarForm(forms.Form):
    variante = forms.TypedChoiceField(label="Modelo, color y largo", coerce=int)
    cantidad = forms.IntegerField(label="Cantidad", min_value=1)

    def __init__(
        self, *args: Any, opciones: list[tuple[int, str]], tope: int, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.fields["variante"].choices = [("", "Elige una correa"), *opciones]  # type: ignore[attr-defined]
        cantidad = self.fields["cantidad"]
        cantidad.initial = 1
        cantidad.validators.append(MaxValueValidator(tope, mensaje_tope(tope)))
        cantidad.widget.attrs["max"] = tope


def estimar_encargo(hoy: date, cantidad: int, tope: int) -> tuple[date | None, str]:
    if not cantidad:
        return None, "Agrega correas al carro para consultar el plazo."
    if cantidad > tope:
        return None, mensaje_tope(tope)
    lunes = hoy - timedelta(days=hoy.weekday())
    semana = primera_semana_consumidor(hoy, cantidad)
    if semana is None:
        return None, "La cantidad supera el cupo semanal disponible. Reduce las unidades."
    if semana != lunes:
        return semana + PLAZO_CONSUMIDOR, f"El primer cupo es la semana del {semana:%d-%m-%Y}."
    return hoy + PLAZO_CONSUMIDOR, "Hay cupo esta semana. El plazo se cuenta desde el abono."


def fotos_productos(producto_ids: Iterable[int]) -> dict[int, FotoProducto]:
    """Primera foto ordenada de cada producto solicitado, en una sola consulta."""
    ids = set(producto_ids)
    if not ids:
        return {}
    fotos: dict[int, FotoProducto] = {}
    for foto in FotoProducto.objects.filter(producto_id__in=ids).order_by("orden", "pk"):
        fotos.setdefault(foto.producto_id, foto)
    return fotos


def _preseleccion(request: HttpRequest, publicadas: dict[int, Any]) -> int | None:
    """Variante elegida desde el catálogo público: `?variante=<id>` o `?producto=<id>`.

    Solo se preselecciona algo que la tienda ofrece hoy; un valor ajeno se ignora.
    """
    try:
        variante = int(request.GET.get("variante", ""))
    except ValueError:
        variante = 0
    if variante in publicadas:
        return variante
    try:
        producto = int(request.GET.get("producto", ""))
    except ValueError:
        return None
    for pk, opcion in publicadas.items():
        if opcion.producto_id == producto:
            return pk
    return None


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def tienda(request: HttpRequest) -> HttpResponse:
    hoy = timezone.localdate()
    tope = tope_por_encargo()
    variantes = list(variantes_en_linea(hoy))
    precios = precios_vigentes((variante.producto_id for variante in variantes), None, hoy)
    publicadas = {
        variante.pk: variante for variante in variantes if variante.producto_id in precios
    }
    disponibles_pt = disponible_pt_por_variantes(publicadas.keys())
    permitir_encargo = ParametrosTienda.vigentes().permitir_encargo_sin_stock

    def _etiqueta_disponibilidad(variante_id: int) -> str:
        disp = disponibles_pt.get(variante_id, 0)
        if disp > 0:
            return f"Disponible ({disp})"
        return "Por encargo" if permitir_encargo else "Agotado"

    opciones = [
        (
            variante.pk,
            f"{variante.producto.nombre} · {variante.get_color_display()} · {variante.largo_cm} cm"
            f" · {pesos(con_iva(precios[variante.producto_id]))}"
            f" · {_etiqueta_disponibilidad(variante.pk)}",
        )
        for variante in publicadas.values()
    ]
    cantidades = carro.leer(request.session, CLAVE_SESION)
    checkout = request.session.get(SESION_CHECKOUT, {})
    if (
        checkout.get("clave")
        and EncargoTienda.objects.filter(
            pago__pedido__clave_operacion=checkout["clave"], pago__estado=EstadoPago.AUTORIZADO
        ).exists()
    ):
        request.session.pop(SESION_CHECKOUT)
        if cantidades == checkout.get("cantidades"):
            cantidades = {}
            request.session.pop(CLAVE_SESION, None)
    vigentes = {pk: cantidad for pk, cantidad in cantidades.items() if int(pk) in publicadas}
    if vigentes != cantidades:
        carro.guardar(request.session, vigentes, CLAVE_SESION)
        messages.warning(
            request, "Quitamos del carro las correas que dejaron de estar disponibles."
        )

    preseleccion = _preseleccion(request, publicadas)
    accion = request.POST.get("accion")
    agregar = AgregarForm(
        request.POST if accion == "agregar" else None,
        opciones=opciones,
        tope=tope,
        initial={"variante": preseleccion},
    )
    if accion == "agregar" and agregar.is_valid():
        # El tope es por encargo: cuenta todo el carro, no solo la línea agregada.
        try:
            variante_id = agregar.cleaned_data["variante"]
            nueva_cant_linea = vigentes.get(str(variante_id), 0) + agregar.cleaned_data["cantidad"]
            if not permitir_encargo and nueva_cant_linea > disponibles_pt.get(variante_id, 0):
                disp = disponibles_pt.get(variante_id, 0)
                if disp == 0:
                    raise carro.CarroLlenoError("Esta variante está agotada en bodega.")
                raise carro.CarroLlenoError(
                    f"Solo quedan {disp} unidad(es) disponibles de esta variante."
                )
            if sum(vigentes.values()) + agregar.cleaned_data["cantidad"] > tope:
                raise carro.CarroLlenoError(mensaje_tope(tope))
            carro.agregar(
                request.session,
                variante_id,
                agregar.cleaned_data["cantidad"],
                clave_sesion=CLAVE_SESION,
                maximo=tope,
            )
        except carro.CarroLlenoError as error:
            agregar.add_error(None, str(error))
        else:
            messages.success(request, "Agregaste las correas al carro.")
            return redirect("tienda:inicio")
    elif accion == "actualizar":
        actualizar = ActualizarCarroForm(request.POST)
        if actualizar.is_valid():
            llave = str(actualizar.cleaned_data["variante"])
            cantidad = actualizar.cleaned_data["cantidad"]
            resto = sum(c for pk, c in vigentes.items() if pk != llave)
            if not permitir_encargo and cantidad > disponibles_pt.get(
                actualizar.cleaned_data["variante"], 0
            ):
                disp = disponibles_pt.get(actualizar.cleaned_data["variante"], 0)
                messages.error(
                    request,
                    f"Solo quedan {disp} unidad(es) disponibles de esta variante.",
                )
            elif cantidad and resto + cantidad > tope:
                messages.error(request, mensaje_tope(tope))
            else:
                carro.actualizar(
                    request.session,
                    actualizar.cleaned_data["variante"],
                    cantidad,
                    clave_sesion=CLAVE_SESION,
                    maximo=tope,
                )
        else:
            messages.error(request, f"Usa una cantidad entre 0 y {tope}.")
        return redirect("tienda:inicio")

    fotos_por_producto = fotos_productos(v.producto_id for v in publicadas.values())
    seleccion_id: int | None = None
    if agregar.is_bound:
        try:
            seleccion_id = int(str(agregar["variante"].value() or ""))
        except ValueError:
            seleccion_id = None
    else:
        seleccion_id = preseleccion
    variante_seleccionada = publicadas.get(seleccion_id) if seleccion_id is not None else None
    foto_seleccionada = (
        fotos_por_producto.get(variante_seleccionada.producto_id)
        if variante_seleccionada is not None
        else None
    )
    precio_seleccionado = (
        pesos(con_iva(precios[variante_seleccionada.producto_id]))
        if variante_seleccionada is not None
        else ""
    )
    fotos_variantes: dict[str, dict[str, Any]] = {}
    for pk_variante, variante in publicadas.items():
        foto = fotos_por_producto.get(variante.producto_id)
        if foto is not None:
            fotos_variantes[str(pk_variante)] = {
                "url": foto.imagen.url,
                "alt": foto.texto_alternativo,
                "nombre": variante.producto.nombre,
                "detalle": (
                    f"{variante.get_color_display()} · {variante.largo_cm} cm · "
                    f"{pesos(con_iva(precios[variante.producto_id]))}"
                ),
                "ancho": foto.ancho,
                "alto": foto.alto,
            }

    lineas = []
    pares: list[tuple[int, Decimal]] = []
    for pk, cantidad in vigentes.items():
        variante = publicadas[int(pk)]
        precio = precios[variante.producto_id]
        pares.append((cantidad, precio))
        lineas.append(
            {
                "variante": variante,
                "cantidad": cantidad,
                "unitario": pesos(con_iva(precio)),
                "foto": fotos_por_producto.get(variante.producto_id),
            }
        )
    total_correas = sum(vigentes.values())
    fecha: date | None
    if vigentes and all(
        disponibles_pt.get(int(pk), 0) >= cantidad for pk, cantidad in vigentes.items()
    ):
        fecha = hoy + PLAZO_DESPACHO_STOCK
        detalle_plazo = (
            "Disponible en bodega de productos terminados. Despacho directo sin fabricación."
        )
    else:
        fecha, detalle_plazo = estimar_encargo(hoy, total_correas, tope)
    return render(
        request,
        "tienda/inicio.html",
        {
            "agregar": agregar,
            "hay_catalogo": bool(publicadas),
            "foto_seleccionada": foto_seleccionada,
            "variante_seleccionada": variante_seleccionada,
            "precio_seleccionado": precio_seleccionado,
            "fotos_variantes": fotos_variantes,
            "lineas": lineas,
            "total_correas": total_correas,
            "total": pesos(total_consumidor(pares)),
            "fecha_estimada": fecha,
            "detalle_plazo": detalle_plazo,
            "max_cantidad": tope,
            "sobre_tope": total_correas > tope,
        },
    )
