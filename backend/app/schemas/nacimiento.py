"""Esquemas Pydantic para registro de partos (NAC-01)."""
import uuid
from datetime import date

from pydantic import BaseModel, Field


class CriaEntrada(BaseModel):
    """Datos de una cría capturados durante el parto."""
    sexo: str = Field(..., pattern="^(hembra|macho)$")
    peso_kg: float = Field(..., gt=0)
    viva: bool
    arete: str | None = Field(default=None, max_length=50)
    folio: str


class NacimientoEntrada(BaseModel):
    """Datos necesarios para registrar un parto."""
    madre_id: uuid.UUID
    padre_id: uuid.UUID | None = None
    fecha_parto: date
    foto_url: str | None = Field(default=None, max_length=500)
    observaciones: str | None = None
    crias: list[CriaEntrada]


class NacimientoSalida(BaseModel):
    """Resumen del parto registrado."""
    nacimiento_id: uuid.UUID
    madre_id: uuid.UUID
    padre_id: uuid.UUID | None = None
    fecha_parto: date
    crias_nacidas: int
    crias_vivas: int
    foto_url: str | None = None

    model_config = {"from_attributes": True}