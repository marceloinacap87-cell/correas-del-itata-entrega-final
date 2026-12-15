from smtplib import SMTPException
from typing import cast
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.mail import send_mail
from django.core.validators import RegexValidator
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar
from apps.tienda.models import EncargoTienda

from .models import AvisoPedido, Pedido


class AvisoForm(forms.Form):
    asunto = forms.CharField(max_length=100, validators=[RegexValidator(r"^[^\r\n]+\Z")])
    texto = forms.CharField(
        label="Mensaje", max_length=1500, widget=forms.Textarea(attrs={"rows": 5})
    )
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


def _destino(pedido: Pedido) -> str:
    if pedido.cliente.correo_contacto:
        return pedido.cliente.correo_contacto
    encargo = (
        EncargoTienda.objects.filter(pago__pedido=pedido).values_list("correo", flat=True).first()
    )
    if encargo:
        return encargo
    correos = list(
        Usuario.objects.filter(cliente=pedido.cliente, is_active=True)
        .values_list("correo", flat=True)
        .distinct()[:2]
    )
    return correos[0] if len(correos) == 1 else ""


def enviar_aviso(aviso_id: int) -> None:
    if not AvisoPedido.objects.filter(pk=aviso_id, estado="pendiente").update(estado="enviando"):
        return
    aviso = AvisoPedido.objects.get(pk=aviso_id)
    try:
        enviado = send_mail(aviso.asunto, aviso.texto, None, [aviso.destino]) == 1
    except (SMTPException, OSError, ValueError):
        enviado = False
    with transaction.atomic():
        aviso.estado = "enviado" if enviado else "fallido"
        aviso.enviado_en = timezone.now() if enviado else None
        aviso.save(update_fields=["estado", "enviado_en"])
        registrar(aviso.usuario, "resultado_aviso_pedido", aviso, aviso.estado)


@login_required
@permission_required("ventas.ver_bandeja", raise_exception=True)
@require_http_methods(["GET", "POST"])
def avisos(request: HttpRequest, numero: int) -> HttpResponse:
    pedido = get_object_or_404(
        Pedido.objects.for_user(request.user).select_related("cliente"), numero=numero
    )
    destino = _destino(pedido)
    formulario = AvisoForm(
        request.POST or None, initial={"asunto": f"Actualización del pedido {numero}"}
    )
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        if not destino:
            formulario.add_error(
                None, "Registra un correo de contacto verificado para este cliente."
            )
        else:
            usuario = cast(Usuario, request.user)
            with transaction.atomic():
                aviso, creado = AvisoPedido.objects.get_or_create(
                    clave=datos["clave"],
                    defaults={**datos, "usuario": usuario, "pedido": pedido, "destino": destino},
                )
                if aviso.pedido_id == pedido.pk and aviso.usuario_id == usuario.pk:
                    if creado:
                        registrar(usuario, "preparar_aviso_pedido", aviso)
                    transaction.on_commit(lambda: enviar_aviso(aviso.pk), robust=True)
                    return redirect("ventas:avisos", numero=numero)
                formulario.add_error(None, "La clave ya pertenece a otro aviso.")
    return render(
        request,
        "operacion.html",
        {
            "titulo": f"Avisos del pedido {numero}",
            "formulario": formulario,
            "volver": reverse("ventas:detalle", args=[numero]),
            "boton": "Enviar aviso",
            "descripcion": f"Destinatario registrado: {destino}"
            if destino
            else "Sin correo de contacto verificado.",
            "columnas": ["Destinatario", "Asunto", "Estado", "Enviado"],
            "filas": [
                (fila.destino, fila.asunto, fila.estado, fila.enviado_en)
                for fila in pedido.avisos.order_by("-pk")[:50]
            ],
        },
    )
