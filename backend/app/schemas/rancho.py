"""Esquemas Pydantic para alta, edicion y consulta de ranchos."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class RanchoEntrada(BaseModel):
    """Datos para crear o actualizar un rancho."""
    nombre: str = Field(..., min_length=2, max_length=150)
    domicilio: str | None = Field(default=None, max_length=255)
    municipio: str | None = Field(default=None, max_length=100)
    estado_geografico: str | None = Field(default=None, max_length=100)
    propietario: str | None = Field(default=None, max_length=150)
    asociacion_id: uuid.UUID | None = None
    dias_destete: int = Field(default=75, ge=1, le=365)


class RanchoSalida(BaseModel):
    """Respuesta publica de un rancho."""
    rancho_id: uuid.UUID
    asociacion_id: uuid.UUID | None = None
    nombre: str
    domicilio: str | None = None
    municipio: str | None = None
    estado_geografico: str | None = None
    propietario: str | None = None
    dias_destete: int
    activo: bool
    creado_en: datetime | None = None

    model_config = {'from_attributes': True}
