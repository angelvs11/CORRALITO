"""Esquemas Pydantic para autenticacion y usuarios."""
import uuid

from pydantic import BaseModel, Field


class LoginEntrada(BaseModel):
    """Datos de inicio de sesion."""
    correo: str = Field(..., min_length=3, max_length=200)
    contrasena: str = Field(..., min_length=1, max_length=128)


class RegistroEntrada(BaseModel):
    """Datos de registro de usuario nuevo."""
    nombre: str = Field(..., min_length=2, max_length=150)
    correo: str = Field(..., min_length=5, max_length=200)
    contrasena: str = Field(..., min_length=6, max_length=128)
    rol: str = Field(default='productor')
    nombre_rancho: str | None = Field(default=None, max_length=150)


class UsuarioSalida(BaseModel):
    """Respuesta publica del usuario autenticado (nunca incluye contrasena)."""
    usuario_id: uuid.UUID
    nombre: str
    correo: str
    rol: str
    rancho_id: uuid.UUID | None = None
    asociacion_id: uuid.UUID | None = None
    activo: bool

    model_config = {'from_attributes': True}
