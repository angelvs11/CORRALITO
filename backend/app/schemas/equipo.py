"""Esquemas Pydantic para cuentas rama (trabajadores), permisos y captura operativa."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class TrabajadorCrearEntrada(BaseModel):
    """Datos para dar de alta una cuenta rama ligada al rancho del dueno."""
    nombre: str = Field(..., min_length=2, max_length=150)
    correo: str = Field(..., min_length=5, max_length=200)
    contrasena: str = Field(..., min_length=6, max_length=128)
    permiso_ver: bool = True
    permiso_capturar: bool = True
    permiso_editar: bool = False
    permiso_exportar: bool = False


class TrabajadorPermisosEntrada(BaseModel):
    """Actualizacion de permisos granulares (ver, capturar, editar, exportar) de un trabajador."""
    permiso_ver: bool = True
    permiso_capturar: bool = False
    permiso_editar: bool = False
    permiso_exportar: bool = False


class TrabajadorSalida(BaseModel):
    """Informacion publica de una cuenta rama."""
    usuario_id: uuid.UUID
    rancho_id: uuid.UUID | None = None
    nombre: str
    correo: str
    rol: str
    permiso_ver: bool
    permiso_capturar: bool
    permiso_editar: bool
    permiso_exportar: bool
    activo: bool
    creado_en: datetime | None = None

    model_config = {'from_attributes': True}


class CapturaAnimalEntrada(BaseModel):
    """Registro rapido de animal en corral (usado para validar permisos capturar/editar)."""
    folio: str = Field(..., min_length=1, max_length=50)
    sexo: str = Field(..., pattern='^(hembra|macho)$')
    arete: str | None = Field(default=None, max_length=50)
    etapa: str | None = Field(default=None, max_length=30)
