"""Seguridad: hash bcrypt, cookies firmadas y dependencia usuario_actual."""
import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi import Depends, HTTPException, Request, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.db import get_db
from app.models.usuario import Usuario

_contexto = CryptContext(schemes=['bcrypt'], deprecated='auto')

NOMBRE_COOKIE_SESION = 'oviapp_sesion'
DURACION_SESION_SEGUNDOS = 60 * 60 * 24 * 7  # 7 dias


class SesionRequerida(Exception):
    """Se lanza cuando una ruta HTML protegida se accede sin sesion valida."""

    def __init__(self, destino: str = '/'):
        self.destino = destino
        super().__init__('Sesion requerida')


def hashear_contrasena(contrasena: str) -> str:
    """Devuelve el hash bcrypt de una contrasena (nunca se guarda en texto plano)."""
    return _contexto.hash(contrasena)


def verificar_contrasena(contrasena: str, hash_guardado: str) -> bool:
    """True si la contrasena coincide con el hash guardado."""
    return _contexto.verify(contrasena, hash_guardado)


def _clave_firma() -> bytes:
    """Obtiene la llave secreta para firmar cookies desde configuracion."""
    secreto = config.secret_key or 'oviapp-corralito-clave-desarrollo-2026'
    return secreto.encode('utf-8')


def crear_cookie_sesion(usuario_id: uuid.UUID | str, rol: str) -> str:
    """Genera un token firmado con HMAC-SHA256 para guardar en cookie."""
    carga = {
        'uid': str(usuario_id),
        'rol': rol,
        'exp': int(time.time()) + DURACION_SESION_SEGUNDOS,
    }
    datos_b64 = base64.urlsafe_b64encode(
        json.dumps(carga, separators=(',', ':')).encode('utf-8')
    ).decode('ascii')
    firma = hmac.new(_clave_firma(), datos_b64.encode('ascii'), hashlib.sha256).hexdigest()
    return f'{datos_b64}.{firma}'


def leer_cookie_sesion(token: str | None) -> dict | None:
    """Valida la firma y vigencia del token de cookie; devuelve el payload o None."""
    if not token or '.' not in token:
        return None
    datos_b64, firma_recibida = token.rsplit('.', 1)
    firma_esperada = hmac.new(
        _clave_firma(), datos_b64.encode('ascii'), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(firma_recibida, firma_esperada):
        return None
    try:
        carga = json.loads(base64.urlsafe_b64decode(datos_b64.encode('ascii')).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(carga, dict) or carga.get('exp', 0) < int(time.time()):
        return None
    if 'uid' not in carga:
        return None
    return carga


def _buscar_usuario_desde_request(request: Request, db: Session) -> Usuario | None:
    """Obtiene el Usuario activo desde la cookie firmada de la peticion, o None."""
    token = request.cookies.get(NOMBRE_COOKIE_SESION)
    carga = leer_cookie_sesion(token)
    if not carga:
        return None
    try:
        usuario_uuid = uuid.UUID(str(carga['uid']))
    except (ValueError, TypeError):
        return None
    usuario = db.query(Usuario).filter(
        Usuario.usuario_id == usuario_uuid,
        Usuario.activo.is_(True),
    ).first()
    return usuario


def usuario_opcional(request: Request, db: Session = Depends(get_db)) -> Usuario | None:
    """Dependencia FastAPI: devuelve el usuario autenticado o None sin redirigir."""
    return _buscar_usuario_desde_request(request, db)


def usuario_actual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    """Dependencia FastAPI para rutas protegidas: exige sesion activa.

    Si no hay sesion valida:
    - En rutas /api/... devuelve HTTP 401.
    - En pantallas HTML redirige a /auth/login mediante SesionRequerida.
    """
    usuario = _buscar_usuario_desde_request(request, db)
    if usuario is not None:
        return usuario

    es_api = request.url.path.startswith('/api/') or 'application/json' in request.headers.get('accept', '')
    if es_api:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Sesion no iniciada o expirada',
        )
    raise SesionRequerida(destino=request.url.path)


def requiere_roles(*roles_permitidos: str):
    """Dependencia FastAPI para restringir acceso a ciertos roles."""
    def _verificar_rol(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if usuario.rol not in roles_permitidos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='No tienes permisos para realizar esta accion',
            )
        return usuario

    return _verificar_rol
