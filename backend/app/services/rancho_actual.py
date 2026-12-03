"""Resuelve con que rancho trabaja el usuario en sesion.

Productor y trabajador solo ven SU rancho. Asociacion y tecnico ven los ranchos
de su asociacion y eligen uno con el parametro `rancho_id`.

Nota: cuando se junte AWS-07 (core/seguridad.py) estas funciones pueden
delegar en `ranchos_permitidos`; la regla es la misma.
"""
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.rancho import Rancho
from app.models.usuario import Usuario

ROLES_MULTIRANCHO = frozenset({'asociacion', 'tecnico'})


def ranchos_del_usuario(db: Session, usuario: Usuario) -> list[Rancho]:
    """Lista de ranchos que el usuario puede ver, ordenados por nombre."""
    if usuario.rol in ROLES_MULTIRANCHO:
        if usuario.asociacion_id is None:
            return []
        consulta = select(Rancho).where(Rancho.asociacion_id == usuario.asociacion_id)
        return list(db.scalars(consulta.order_by(Rancho.nombre)))
    if usuario.rancho_id is None:
        return []
    rancho = db.get(Rancho, usuario.rancho_id)
    return [rancho] if rancho is not None else []


def puede_ver_rancho(db: Session, usuario: Usuario, rancho_id: uuid.UUID) -> bool:
    """True si el usuario tiene acceso al rancho indicado."""
    return any(r.rancho_id == rancho_id for r in ranchos_del_usuario(db, usuario))


def resolver_rancho(db: Session, usuario: Usuario, rancho_id: uuid.UUID | None = None) -> Rancho:
    """Devuelve el rancho de trabajo; 404 si no existe o no es del usuario.

    Sin `rancho_id` se usa el rancho propio (o el primero, para asociacion/tecnico).
    """
    ranchos = ranchos_del_usuario(db, usuario)
    if not ranchos:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='No tienes ranchos asignados')
    if rancho_id is None:
        return ranchos[0]
    for rancho in ranchos:
        if rancho.rancho_id == rancho_id:
            return rancho
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='No encontrado')


def obtener_del_rancho(db: Session, modelo, llave, usuario: Usuario):
    """Regresa el registro si existe y es de un rancho permitido; si no, 404.

    Se responde 404 (no 403) para no revelar que existe en otro rancho.
    """
    registro = db.get(modelo, llave)
    if registro is None or not puede_ver_rancho(db, usuario, registro.rancho_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='No encontrado')
    return registro


def exigir_rol(usuario: Usuario, *roles: str) -> None:
    """Lanza 403 si el rol del usuario no esta en `roles`."""
    if usuario.rol not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='No tienes permisos para realizar esta accion',
        )
