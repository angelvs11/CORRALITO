"""Catalogo Raza: razas ovinas disponibles (en lugar de texto libre)."""
import uuid

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Raza(Base):
    """Raza de ovino. Catalogo global (no lleva rancho_id)."""

    __tablename__ = 'razas'

    raza_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
