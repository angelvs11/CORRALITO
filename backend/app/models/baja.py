"""Modelo Baja: registro de la salida de un animal (el animal no se borra)."""
import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Baja(Base):
    """Baja por venta, muerte o desecho. Debe actualizar animales.estado y fecha_baja."""

    __tablename__ = 'bajas'
    __table_args__ = (
        CheckConstraint("tipo IN ('vendido', 'muerto', 'desecho')", name='ck_bajas_tipo'),
        CheckConstraint('precio IS NULL OR precio >= 0', name='ck_bajas_precio_no_negativo'),
    )

    baja_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    animal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('animales.animal_id'), index=True)
    motivo_baja_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('motivos_baja.motivo_baja_id'), nullable=True)
    fecha: Mapped[date] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(10))
    detalle: Mapped[str | None] = mapped_column(Text)
    precio: Mapped[float | None] = mapped_column(Numeric(10, 2))
    comprador: Mapped[str | None] = mapped_column(String(150))
    registrado_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('usuarios.usuario_id'), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
