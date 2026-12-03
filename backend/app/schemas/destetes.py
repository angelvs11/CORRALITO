"""Esquemas de entrada de destetes (DES-01)."""
from datetime import date

from pydantic import BaseModel


class ConfirmarDesteteEntrada(BaseModel):
    """Fecha real del destete; si no se manda, se usa hoy."""

    fecha: date | None = None
