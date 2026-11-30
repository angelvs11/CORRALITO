"""Modelo BitacoraCorreccion: rastro de correcciones hechas por asociacion/tecnico."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class BitacoraCorreccion(Base):
    """Valor anterior, valor nuevo, motivo, usuario y fecha de cada correccion."""

    __tablename__ = 'bitacora_correcciones'

    bitacora_correccion_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('usuarios.usuario_id'))
    tabla: Mapped[str] = mapped_column(String(60))
    registro_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # id del registro corregido
    campo: Mapped[str] = mapped_column(String(60))
    valor_anterior: Mapped[str | None] = mapped_column(Text)
    valor_nuevo: Mapped[str | None] = mapped_column(Text)
    motivo: Mapped[str] = mapped_column(Text)
    foto_evidencia_url: Mapped[str | None] = mapped_column(String(500))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
