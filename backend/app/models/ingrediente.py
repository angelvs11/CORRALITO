"""Modelos Ingrediente (catalogo global) y PrecioIngrediente (precio por rancho)."""
import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# Clasificacion del catalogo (ALI-01): granos, forrajes, pastas proteicas, etc.
TIPOS_INGREDIENTE = ('grano', 'forraje', 'proteico', 'subproducto', 'mineral')


class Ingrediente(Base):
    """Catalogo de ingredientes. El % de proteina es fijo; no lleva rancho_id
    porque es un catalogo compartido por todos los ranchos."""

    __tablename__ = 'ingredientes'
    __table_args__ = (
        CheckConstraint('proteina_pct BETWEEN 0 AND 100', name='ck_ingredientes_proteina_pct'),
        CheckConstraint(
            "tipo IS NULL OR tipo IN ('grano', 'forraje', 'proteico', 'subproducto', 'mineral')",
            name='ck_ingredientes_tipo'),
    )

    ingrediente_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), unique=True)
    proteina_pct: Mapped[float] = mapped_column(Numeric(5, 2))
    tipo: Mapped[str | None] = mapped_column(String(20))


class PrecioIngrediente(Base):
    """Precio por kg que cada productor edita para su rancho."""

    __tablename__ = 'precios_ingredientes'
    __table_args__ = (
        UniqueConstraint('rancho_id', 'ingrediente_id', name='uq_precios_rancho_ingrediente'),
        CheckConstraint('precio_kg >= 0', name='ck_precios_ingredientes_precio_no_negativo'),
    )

    precio_ingrediente_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    ingrediente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ingredientes.ingrediente_id'))
    precio_kg: Mapped[float] = mapped_column(Numeric(10, 2))

    ingrediente = relationship('Ingrediente')
