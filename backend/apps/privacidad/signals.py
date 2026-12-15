"""Minimización de perfiles Google al añadirlos o actualizarlos."""

from allauth.socialaccount.signals import social_account_added, social_account_updated
from django.dispatch import receiver


def minimizar(cuenta):
    if cuenta.provider == "google":
        cuenta.extra_data = {
            k: v
            for k, v in cuenta.extra_data.items()
            if k in ("sub", "email", "email_verified", "name")
        }


@receiver(social_account_added)
@receiver(social_account_updated)
def minimizar_google(sender, request, sociallogin, **kwargs):
    minimizar(sociallogin.account)
    sociallogin.account.save(update_fields=["extra_data"])
