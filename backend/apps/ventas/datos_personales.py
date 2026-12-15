from typing import cast
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.cuentas.models import Usuario
from apps.cuentas.services import registrar

from .models import Cliente, SolicitudDatos
from .rut import normalizar_rut, validar_rut

CAMPOS = ("razon_social", "rut", "giro", "direccion", "ciudad", "correo_contacto", "telefono")


class DatosForm(forms.Form):
    tipo = forms.ChoiceField(choices=SolicitudDatos.Tipo.choices)
    verificada = forms.BooleanField(
        label="Verifiqué la identidad y la legitimación de quien solicita"
    )
    referencia = forms.CharField(label="Referencia interna de la solicitud", max_length=120)
    razon_social = forms.CharField(label="Nombre o razón social", max_length=150, required=False)
    rut = forms.CharField(label="RUT", max_length=12, required=False, validators=[validar_rut])
    giro = forms.CharField(max_length=150, required=False)
    direccion = forms.CharField(label="Dirección", max_length=200, required=False)
    ciudad = forms.CharField(max_length=80, required=False)
    correo_contacto = forms.EmailField(label="Correo de contacto", required=False)
    telefono = forms.CharField(label="Teléfono", max_length=30, required=False)
    clave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


@never_cache
@login_required
@permission_required("ventas.ver_bandeja", raise_exception=True)
@require_http_methods(["GET", "POST"])
def datos_personales(request: HttpRequest, cliente_id: int) -> HttpResponse:
    cliente = get_object_or_404(Cliente, pk=cliente_id)
    formulario = DatosForm(request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        usuario = cast(Usuario, request.user)
        datos = formulario.cleaned_data
        with transaction.atomic():
            cliente = Cliente.objects.select_for_update().get(pk=cliente_id)
            existente = SolicitudDatos.objects.filter(clave=datos["clave"]).first()
            if existente:
                if existente.cliente_id == cliente.pk and existente.usuario_id == usuario.pk:
                    return redirect("datos_personales", cliente_id=cliente_id)
                formulario.add_error(None, "La clave ya pertenece a otra solicitud.")
            if not formulario.errors:
                cambios = (
                    {
                        campo: datos[campo]
                        for campo in CAMPOS
                        if datos[campo] and datos[campo] != getattr(cliente, campo)
                    }
                    if datos["tipo"] == SolicitudDatos.Tipo.RECTIFICACION
                    else {}
                )
                if "rut" in cambios:
                    cambios["rut"] = normalizar_rut(cambios["rut"])
                    if Cliente.objects.exclude(pk=cliente.pk).filter(rut=cambios["rut"]).exists():
                        formulario.add_error("rut", "Este RUT ya pertenece a otro cliente.")
                if datos["tipo"] == SolicitudDatos.Tipo.RECTIFICACION and not cambios:
                    formulario.add_error(None, "Ingresa al menos un dato corregido.")
                if not formulario.errors:
                    for campo, valor in cambios.items():
                        setattr(cliente, campo, valor)
                    if cambios:
                        cliente.save(update_fields=list(cambios))
                    fila = SolicitudDatos.objects.create(
                        cliente=cliente,
                        usuario=usuario,
                        clave=datos["clave"],
                        tipo=datos["tipo"],
                        referencia=datos["referencia"],
                        campos=", ".join(cambios),
                    )
                    registrar(usuario, "atender_solicitud_datos", fila, fila.tipo)
                    return redirect("datos_personales", cliente_id=cliente_id)
    return render(
        request,
        "ventas/datos_personales.html",
        {
            "cliente": cliente,
            "formulario": formulario,
            "filas": cliente.solicitudes_datos.order_by("-pk")[:50],
        },
    )
