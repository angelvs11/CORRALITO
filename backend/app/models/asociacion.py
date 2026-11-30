"""Modelo Asociacion: agrupa ranchos (la usa el rol asociacion)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Asociacion(Base):
    """Asociacion ganadera a la que pertenecen varios ranchos."""

    __tablename__ = 'asociaciones'

    asociacion_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(150), unique=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
