"""Esquemas de entrada de la cartilla sanitaria (SAN-01)."""
import uuid
from datetime import date

from pydantic import BaseModel, Field


class AplicacionEntrada(BaseModel):
    """Una aplicacion (vacuna, desparasitante, vitaminas...) a uno o varios animales."""

    animal_ids: list[uuid.UUID] = Field(min_length=1)
    tipo_evento_sanitario_id: uuid.UUID
    fecha: date
    producto: str | None = Field(default=None, max_length=150)
    dosis: str | None = Field(default=None, max_length=80)
    via_aplicacion: str | None = None
    dias_retiro: int | None = Field(default=None, ge=0, le=365)
    fecha_proxima: date | None = None
    observaciones: str | None = Field(default=None, max_length=2000)
