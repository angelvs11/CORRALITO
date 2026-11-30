"""Modelos Formula (racion alimenticia) y FormulaIngrediente (su composicion)."""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Formula(Base):
    """Formula de alimentacion de un rancho."""

    __tablename__ = 'formulas'

    formula_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    nombre: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str | None] = mapped_column(String(255))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FormulaIngrediente(Base):
    """Ingrediente dentro de una formula, con su porcentaje de inclusion."""

    __tablename__ = 'formulas_ingredientes'
    __table_args__ = (
        UniqueConstraint('formula_id', 'ingrediente_id', name='uq_formula_ingrediente'),
        CheckConstraint('porcentaje BETWEEN 0 AND 100', name='ck_formulas_ingredientes_porcentaje'),
    )

    formula_ingrediente_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    formula_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('formulas.formula_id'), index=True)
    ingrediente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ingredientes.ingrediente_id'))
    porcentaje: Mapped[float] = mapped_column(Numeric(5, 2))
