"""Modelo Pesaje: registro de peso de un animal."""
import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Pesaje(Base):
    """Peso en kg. Ganancia diaria = (peso final - peso inicial) / dias."""

    __tablename__ = 'pesajes'
    __table_args__ = (
        CheckConstraint('peso_kg > 0', name='ck_pesajes_peso_positivo'),
        CheckConstraint(
            "tipo IS NULL OR tipo IN ('nacimiento', 'destete', '120d', '150d', 'evaluacion')",
            name='ck_pesajes_tipo'),
        CheckConstraint(
            'circunferencia_testicular_cm IS NULL OR circunferencia_testicular_cm > 0',
            name='ck_pesajes_circunferencia_positiva'),
    )

    pesaje_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    animal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('animales.animal_id'), index=True)
    fecha: Mapped[date] = mapped_column(Date)
    peso_kg: Mapped[float] = mapped_column(Numeric(6, 2))
    tipo: Mapped[str | None] = mapped_column(String(30))  # nacimiento, destete, 120d, 150d, evaluacion
    circunferencia_testicular_cm: Mapped[float | None] = mapped_column(Numeric(5, 2))  # solo machos
    registrado_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('usuarios.usuario_id'), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
