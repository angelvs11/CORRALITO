"""Modelo OperacionSync: bitacora de operaciones que manda el celular (AWS-06).

La llave primaria es el id que genera el celular. Si el mismo lote se reenvia,
la operacion ya existe y no se vuelve a aplicar (idempotencia).
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, JSON, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

ESTADOS_OPERACION = ('aplicada', 'rechazada', 'en_revision')


class OperacionSync(Base):
    """Una operacion recibida: que se pidio, quien, cuando y que paso con ella."""

    __tablename__ = 'operaciones_sync'
    __table_args__ = (
        CheckConstraint(
            "estado IN ('aplicada', 'rechazada', 'en_revision')",
            name='ck_operaciones_sync_estado'),
    )

    operacion_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # lo genera el celular
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('usuarios.usuario_id'), index=True)
    tipo: Mapped[str] = mapped_column(String(50))
    estado: Mapped[str] = mapped_column(String(20))
    motivo: Mapped[str | None] = mapped_column(Text)  # por que se rechazo o quedo en revision
    datos: Mapped[dict] = mapped_column(JSON)
    capturada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # fecha en el celular
    recibida_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
