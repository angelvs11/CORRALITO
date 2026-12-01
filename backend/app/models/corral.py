"""Modelo Corral: division fisica del rancho donde se ubican los animales."""
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Corral(Base):
    """Corral o potrero de un rancho."""

    __tablename__ = 'corrales'
    __table_args__ = (UniqueConstraint('rancho_id', 'nombre', name='uq_corrales_rancho_nombre'),)

    corral_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    nombre: Mapped[str] = mapped_column(String(100))
    descripcion: Mapped[str | None] = mapped_column(String(255))
