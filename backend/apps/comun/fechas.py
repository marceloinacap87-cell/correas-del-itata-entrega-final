"""Límites de días locales (America/Santiago) como instantes con zona horaria."""

from datetime import date, datetime, time, timedelta

from django.utils import timezone


def inicio_dia(dia: date) -> datetime:
    """Primer instante del día en la zona actual (aware)."""
    return timezone.make_aware(datetime.combine(dia, time.min), timezone.get_current_timezone())


def limites_dias(desde: date, hasta: date) -> tuple[datetime, datetime]:
    """Rango [inicio de `desde`, inicio del día siguiente a `hasta`) para filtrar con __gte/__lt.

    Filtrar así, y no con `campo__date`, deja usar el índice del DateTimeField en PostgreSQL.
    """
    return inicio_dia(desde), inicio_dia(hasta + timedelta(days=1))
