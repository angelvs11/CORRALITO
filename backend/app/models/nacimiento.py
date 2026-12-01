"""Modelo Nacimiento: evento de parto de una madre (la tarjeta lo llama partos)."""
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class Nacimiento(Base):
    """Parto registrado. El productor no lo edita ni borra; solo asociacion/tecnico
    corrigen, dejando rastro en bitacora_correcciones."""

    __tablename__ = 'nacimientos'
    __table_args__ = (
        CheckConstraint('crias_nacidas BETWEEN 1 AND 5', name='ck_nacimientos_crias_nacidas'),
        CheckConstraint(
            'crias_vivas IS NULL OR (crias_vivas >= 0 AND crias_vivas <= crias_nacidas)',
            name='ck_nacimientos_crias_vivas'),
        CheckConstraint(
            'fecha_destete IS NULL OR fecha_destete > fecha_parto',
            name='ck_nacimientos_destete_despues_del_parto'),
    )

    nacimiento_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    madre_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('animales.animal_id'), index=True)
    padre_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('animales.animal_id'), nullable=True)
    fecha_parto: Mapped[date] = mapped_column(Date, index=True)
    crias_nacidas: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text('1'))  # prolificidad = crias / partos
    crias_vivas: Mapped[int | None] = mapped_column(Integer)
    fecha_destete: Mapped[date | None] = mapped_column(Date)  # se llena al confirmar el destete
    foto_url: Mapped[str | None] = mapped_column(String(500))
    observaciones: Mapped[str | None] = mapped_column(Text)
    registrado_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('usuarios.usuario_id'), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    madre = relationship('Animal', foreign_keys=[madre_id])
    padre = relationship('Animal', foreign_keys=[padre_id])
