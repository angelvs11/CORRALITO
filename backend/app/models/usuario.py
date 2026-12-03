"""Modelo Usuario: productor, trabajador (cuenta rama), asociacion o tecnico."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Uuid, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

ROLES = ('productor', 'trabajador', 'asociacion', 'tecnico')
PERMISOS_RAMA = ('ver', 'capturar', 'editar', 'exportar')


class Usuario(Base):
    """Usuario del sistema. Las cuentas rama (trabajador) tienen permisos definidos por el dueno."""

    __tablename__ = 'usuarios'
    __table_args__ = (
        CheckConstraint(
            "rol IN ('productor', 'trabajador', 'asociacion', 'tecnico')",
            name='ck_usuarios_rol'),
    )

    usuario_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('ranchos.rancho_id'), nullable=True, index=True)
    asociacion_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('asociaciones.asociacion_id'), nullable=True, index=True)
    nombre: Mapped[str] = mapped_column(String(150))
    correo: Mapped[str] = mapped_column(String(200), unique=True)
    contrasena_hash: Mapped[str] = mapped_column(String(255))  # bcrypt (passlib)
    rol: Mapped[str] = mapped_column(String(20))

    # Permisos granulares para cuentas rama (definidos por el productor dueno del rancho)
    permiso_ver: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    permiso_capturar: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    permiso_editar: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    permiso_exportar: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    rancho = relationship('Rancho')
    asociacion = relationship('Asociacion')
