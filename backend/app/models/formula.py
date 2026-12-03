"""Modelos Formula (racion alimenticia) y FormulaIngrediente (su composicion)."""
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# Las 5 etapas de alimentacion (ALI-02). Cada rancho tiene una formula por etapa.
ETAPAS_ALIMENTICIAS = ('lactancia', 'crecimiento', 'desarrollo', 'engorda', 'mantenimiento')


class Formula(Base):
    """Formula de alimentacion de un rancho. Si tiene etapa, es la dieta de esa etapa."""

    __tablename__ = 'formulas'
    __table_args__ = (
        UniqueConstraint('rancho_id', 'etapa', name='uq_formulas_rancho_etapa'),
        CheckConstraint(
            "etapa IS NULL OR etapa IN "
            "('lactancia', 'crecimiento', 'desarrollo', 'engorda', 'mantenimiento')",
            name='ck_formulas_etapa'),
        CheckConstraint(
            'proteina_objetivo_pct IS NULL OR proteina_objetivo_pct BETWEEN 0 AND 100',
            name='ck_formulas_proteina_objetivo_pct'),
    )

    formula_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    nombre: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str | None] = mapped_column(String(255))
    etapa: Mapped[str | None] = mapped_column(String(20))
    proteina_objetivo_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ingredientes = relationship(
        'FormulaIngrediente', cascade='all, delete-orphan',
        order_by='FormulaIngrediente.porcentaje.desc()')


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

    ingrediente = relationship('Ingrediente')
