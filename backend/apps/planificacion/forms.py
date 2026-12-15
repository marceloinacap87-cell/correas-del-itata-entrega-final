"""Formularios de estaciones, tiempos estándar y calendario."""

from datetime import date

from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.catalogo.models import Producto
from apps.cuentas.models import Rol, Usuario

from .models import Estacion


class EstacionForm(forms.ModelForm):
    class Meta:
        model = Estacion
        fields = ("nombre", "orden", "responsable", "activa")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"].queryset = (
            Usuario.objects.filter(
                Q(
                    is_active=True,
                    asignaciones_rol__rol__in=(Rol.DUENO, Rol.JEFE_PRODUCCION, Rol.OPERARIO),
                    asignaciones_rol__revocado_en__isnull=True,
                )
                | Q(pk=self.instance.responsable_id)
            )
            .distinct()
            .order_by("nombre", "correo")
        )
        if self.instance.pk and self.instance.nombre.casefold() == "teñido":
            self.fields["nombre"].disabled = True
            self.fields[
                "nombre"
            ].help_text = "El motor identifica esta estación para aplicar el secado."

    def clean_orden(self) -> int:
        orden = self.cleaned_data["orden"]
        if orden < 1:
            raise forms.ValidationError("El orden debe comenzar en 1.")
        return orden


class TiempoForm(forms.Form):
    estacion = forms.ModelChoiceField(
        queryset=Estacion.objects.filter(activa=True), label="Estación"
    )
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True))
    minutos_100u = forms.DecimalField(
        label="Minutos por 100 correas", min_value=0, max_digits=8, decimal_places=2
    )
    preparacion_min = forms.DecimalField(
        label="Preparación por pedido (min)", min_value=0, max_digits=8, decimal_places=2
    )
    vigente_desde = forms.DateField(
        label="Vigente desde",
        initial=timezone.localdate,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    motivo = forms.CharField(max_length=100)

    def clean_vigente_desde(self) -> date:
        fecha = self.cleaned_data["vigente_desde"]
        if fecha < timezone.localdate():
            raise forms.ValidationError("Elige hoy o una fecha posterior.")
        return fecha


class CalendarioForm(forms.Form):
    estacion = forms.ModelChoiceField(
        queryset=Estacion.objects.filter(activa=True),
        label="Estación afectada",
        required=False,
        empty_label="Todo el taller",
    )
    fecha = forms.DateField(widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    minutos_disponibles = forms.IntegerField(
        label="Minutos de jornada",
        min_value=0,
        help_text="Usa 0 para un cierre, una ausencia o una máquina detenida todo el día.",
    )
    motivo = forms.CharField(max_length=100)

    def clean_fecha(self) -> date:
        fecha = self.cleaned_data["fecha"]
        if fecha < timezone.localdate():
            raise forms.ValidationError("Elige hoy o una fecha posterior.")
        return fecha
