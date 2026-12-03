"""Modelo Rancho: unidad de aislamiento de datos del sistema."""
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class Rancho(Base):
    """Rancho ovino. Todas las tablas de datos cuelgan de aqui via rancho_id."""

    __tablename__ = 'ranchos'
    __table_args__ = (
        CheckConstraint('dias_destete > 0', name='ck_ranchos_dias_destete_positivo'),
    )

    rancho_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    asociacion_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('asociaciones.asociacion_id'), nullable=True, index=True)
    nombre: Mapped[str] = mapped_column(String(150))
    domicilio: Mapped[str | None] = mapped_column(String(255))
    municipio: Mapped[str | None] = mapped_column(String(100))
    estado_geografico: Mapped[str | None] = mapped_column(String(100))
    propietario: Mapped[str | None] = mapped_column(String(150))
    dias_destete: Mapped[int] = mapped_column(
        Integer, default=75, server_default=text('75'))  # configurable por rancho
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    asociacion = relationship('Asociacion')
