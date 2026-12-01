"""Catalogo MotivoBaja: razones por las que un animal sale del hato."""
import uuid

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class MotivoBaja(Base):
    """Motivo de baja (venta, muerte, desecho...). Catalogo global."""

    __tablename__ = 'motivos_baja'

    motivo_baja_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), unique=True)
