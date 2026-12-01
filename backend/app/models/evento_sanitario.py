"""Modelo EventoSanitario: cartilla sanitaria (vacunas, desparasitaciones, tratamientos)."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# Forma de aplicacion del producto (SAN-01)
VIAS_APLICACION = ('subcutanea', 'intramuscular', 'oral', 'topica', 'intranasal', 'otra')


class EventoSanitario(Base):
    """Evento de sanidad aplicado a un animal."""

    __tablename__ = 'eventos_sanitarios'
    __table_args__ = (
        CheckConstraint(
            'fecha_proxima IS NULL OR fecha_proxima >= fecha',
            name='ck_eventos_sanitarios_proxima_despues'),
        CheckConstraint(
            'dias_retiro IS NULL OR dias_retiro >= 0',
            name='ck_eventos_sanitarios_dias_retiro_no_negativo'),
        CheckConstraint(
            "via_aplicacion IS NULL OR via_aplicacion IN "
            "('subcutanea', 'intramuscular', 'oral', 'topica', 'intranasal', 'otra')",
            name='ck_eventos_sanitarios_via_aplicacion'),
    )

    evento_sanitario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    animal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('animales.animal_id'), index=True)
    tipo_evento_sanitario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey('tipos_evento_sanitario.tipo_evento_sanitario_id'))
    fecha: Mapped[date] = mapped_column(Date)
    producto: Mapped[str | None] = mapped_column(String(150))
    dosis: Mapped[str | None] = mapped_column(String(80))
    via_aplicacion: Mapped[str | None] = mapped_column(String(20))
    dias_retiro: Mapped[int | None] = mapped_column(Integer)  # tiempo de retiro antes de venta
    fecha_proxima: Mapped[date | None] = mapped_column(Date)
    observaciones: Mapped[str | None] = mapped_column(Text)
    registrado_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('usuarios.usuario_id'), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    animal = relationship('Animal')
    tipo = relationship('TipoEventoSanitario')
