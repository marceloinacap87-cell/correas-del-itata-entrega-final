"""Formularios de la administración de usuarios (HU-54)."""

from typing import Any, cast

from django import forms

from apps.ventas.models import Cliente

from .models import MAX_MOTIVO, Rol


class FiltroUsuariosForm(forms.Form):
    """Filtro de la lista de usuarios por rol y estado del acceso."""

    rol = forms.ChoiceField(label="Rol", required=False, choices=[("", "Todos"), *Rol.choices])
    estado = forms.ChoiceField(
        label="Acceso",
        required=False,
        choices=[("", "Todos"), ("activos", "Activos"), ("desactivados", "Desactivados")],
    )


class UsuarioForm(forms.Form):
    """Datos de un usuario. El correo solo se pide al crear: es su identificador de ingreso."""

    correo = forms.EmailField(label="Correo", max_length=150)
    nombre = forms.CharField(label="Nombre", max_length=120)
    rol = forms.ChoiceField(label="Rol")
    cliente = forms.ModelChoiceField(
        label="Cliente",
        queryset=Cliente.objects.order_by("codigo", "razon_social"),
        required=False,
        empty_label="Sin cliente",
        help_text="Obligatorio para Cliente empresa.",
    )
    motivo = forms.CharField(label="Motivo", max_length=120, help_text="Queda en la bitácora.")

    def __init__(
        self, *args: Any, es_creacion: bool = True, permite_dueno: bool = True, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        campo = cast(forms.ChoiceField, self.fields["rol"])
        campo.choices = [
            ("", "Elige el rol"),
            *(
                (valor, etiqueta)
                for valor, etiqueta in Rol.choices
                if permite_dueno or valor != Rol.DUENO
            ),
        ]
        if not es_creacion:
            del self.fields["correo"]


class GestionRolForm(forms.Form):
    rol = forms.ChoiceField(label="Rol", choices=Rol.choices)
    motivo = forms.CharField(label="Motivo", max_length=MAX_MOTIVO)


class AccesoForm(forms.Form):
    """Motivo de activar, desactivar o cerrar las sesiones de un usuario."""

    motivo = forms.CharField(label="Motivo", max_length=MAX_MOTIVO)
