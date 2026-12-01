"""Exportaciones principales del nucleo."""
from app.core.security import (
    NOMBRE_COOKIE_SESION,
    SesionRequerida,
    crear_cookie_sesion,
    hashear_contrasena,
    leer_cookie_sesion,
    requiere_roles,
    usuario_actual,
    usuario_opcional,
    verificar_contrasena,
)

__all__ = [
    'NOMBRE_COOKIE_SESION',
    'SesionRequerida',
    'crear_cookie_sesion',
    'hashear_contrasena',
    'leer_cookie_sesion',
    'requiere_roles',
    'usuario_actual',
    'usuario_opcional',
    'verificar_contrasena',
]
