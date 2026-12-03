"""Esquemas Pydantic para bajas y % de mortalidad (IND-03)."""
import uuid
from datetime import date

from pydantic import BaseModel, Field


class BajaEntrada(BaseModel):
    """Datos para dar de baja un animal (muerte, venta o desecho)."""
    animal_id: uuid.UUID
    tipo: str = Field(..., pattern='^(muerto|vendido|desecho)$')
    fecha: date
    motivo_baja_id: uuid.UUID
    detalle: str | None = None
    precio: float | None = Field(default=None, ge=0)
    comprador: str | None = Field(default=None, max_length=150)


class BajaSalida(BaseModel):
    """Baja registrada con los datos del animal y su causa."""
    baja_id: uuid.UUID
    animal_id: uuid.UUID
    folio: str
    arete: str | None = None
    sexo: str
    madre_id: uuid.UUID | None = None
    tipo: str
    tipo_etiqueta: str
    fecha: date
    motivo_baja_id: uuid.UUID | None = None
    causa: str | None = None
    detalle: str | None = None
    precio: float | None = None
    comprador: str | None = None


class MortalidadSalida(BaseModel):
    """% de mortalidad al nacimiento (nacimiento a destete) del ultimo periodo."""
    desde: date
    hasta: date
    crias_nacidas: int
    crias_muertas: int
    porcentaje: float | None = None
    meta_porcentaje: float
    alerta: bool
