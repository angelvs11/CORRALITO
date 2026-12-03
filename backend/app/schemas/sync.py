"""Esquemas Pydantic de la sincronizacion offline (AWS-06)."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field

MAX_OPERACIONES_POR_LOTE = 200


class OperacionEntrada(BaseModel):
    """Una operacion pendiente en el celular."""
    id: uuid.UUID  # lo genera el celular; es la llave de idempotencia
    tipo: str = Field(..., min_length=1, max_length=50)  # ej. 'pesaje.registrar'
    datos: dict = Field(default_factory=dict)
    capturada_en: datetime | None = None  # fecha en que se capturo en el celular
    rancho_id: uuid.UUID | None = None  # opcional: si viene, debe ser el rancho activo


class LoteEntrada(BaseModel):
    """Lote de operaciones pendientes. El usuario sale de la sesion, no del lote."""
    dispositivo: str | None = Field(default=None, max_length=100)
    operaciones: list[OperacionEntrada] = Field(..., max_length=MAX_OPERACIONES_POR_LOTE)


class ResultadoOperacion(BaseModel):
    """Que paso con cada operacion: aplicada, duplicada, rechazada o en_revision."""
    id: uuid.UUID
    estado: str
    motivo: str | None = None


class ResumenLote(BaseModel):
    aplicadas: int = 0
    duplicadas: int = 0
    rechazadas: int = 0
    en_revision: int = 0


class LoteSalida(BaseModel):
    resumen: ResumenLote
    resultados: list[ResultadoOperacion]
