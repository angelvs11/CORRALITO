"""Esquemas de entrada de alimentacion (ALI-01, ALI-02, ALI-03)."""
import uuid
from decimal import Decimal

from pydantic import BaseModel, Field


class PrecioEntrada(BaseModel):
    """Precio por kg que captura el productor."""

    precio_kg: Decimal = Field(ge=0, le=100000)


class LineaFormulaEntrada(BaseModel):
    """Ingrediente y su % de inclusion en la formula."""

    ingrediente_id: uuid.UUID
    porcentaje: Decimal = Field(gt=0, le=100)


class ComposicionEntrada(BaseModel):
    """Composicion completa de una formula; los % deben sumar 100."""

    ingredientes: list[LineaFormulaEntrada] = Field(min_length=1)


class SimulacionEntrada(BaseModel):
    """Cambiar un ingrediente por otro (todo o una parte)."""

    ingrediente_sale_id: uuid.UUID
    ingrediente_entra_id: uuid.UUID
    porcentaje_sustituido: Decimal = Field(default=Decimal(100), gt=0, le=100)
    guardar: bool = False
