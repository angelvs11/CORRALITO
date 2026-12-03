"""Esquemas Pydantic de la lista "Revisar para desecho" (IND-04)."""
import uuid

from pydantic import BaseModel


class HembraDesechoSalida(BaseModel):
    """Hembra activa que conviene revisar para desecho y sus motivos."""
    animal_id: uuid.UUID
    folio: str
    arete: str | None = None
    edad_meses: int | None = None
    tipos: list[str]
    motivos: list[str]


class DesechoSalida(BaseModel):
    """Lista de desecho del rancho activo con sus contadores."""
    total: int
    improductiva: int
    mala_madre: int
    hembras: list[HembraDesechoSalida]
