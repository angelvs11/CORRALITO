"""Utilidades de fecha en la zona del proyecto (America/Mexico_City)."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

ZONA = ZoneInfo('America/Mexico_City')


def hoy_mx() -> date:
    """Fecha de hoy en America/Mexico_City."""
    return datetime.now(ZONA).date()
