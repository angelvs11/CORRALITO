"""Esquemas Pydantic para alta, edicion, selector multi-rancho y resumen operativo."""
import uuid
from datetime import date, datetime
from decimal import Decimal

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


class SeleccionarRanchoEntrada(BaseModel):
    """Peticion JSON para cambiar el rancho activo en sesion (roles asociacion/tecnico)."""
    rancho_id: uuid.UUID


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


class AnimalResumenSalida(BaseModel):
    """Resumen de animal activo dentro del rancho seleccionado."""
    animal_id: uuid.UUID
    folio: str
    arete: str | None = None
    sexo: str
    etapa: str | None = None
    estado_reproductivo: str | None = None
    estado: str

    model_config = {'from_attributes': True}


class PartoResumenSalida(BaseModel):
    """Resumen de parto/nacimiento registrado en el rancho seleccionado."""
    nacimiento_id: uuid.UUID
    madre_id: uuid.UUID
    madre_folio: str | None = None
    fecha_parto: date
    crias_nacidas: int
    crias_vivas: int | None = None
    observaciones: str | None = None


class PesajeResumenSalida(BaseModel):
    """Resumen de pesaje registrado en el rancho seleccionado."""
    pesaje_id: uuid.UUID
    animal_id: uuid.UUID
    animal_folio: str | None = None
    fecha: date
    peso_kg: Decimal
    tipo: str | None = None


class ResumenRanchoSalida(BaseModel):
    """Vista consolidada del rancho activo: datos generales, animales, partos y pesajes."""
    rancho: RanchoSalida
    animales: list[AnimalResumenSalida]
    partos: list[PartoResumenSalida]
    pesajes: list[PesajeResumenSalida]
