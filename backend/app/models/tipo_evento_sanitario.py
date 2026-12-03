"""Catalogo TipoEventoSanitario: vacuna, desparasitacion, tratamiento, etc."""
import uuid

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TipoEventoSanitario(Base):
    """Tipo de evento de la cartilla sanitaria. Catalogo global."""

    __tablename__ = 'tipos_evento_sanitario'

    tipo_evento_sanitario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
