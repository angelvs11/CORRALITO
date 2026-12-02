"""Seguridad: hash bcrypt, cookies firmadas, usuario_actual y rancho_activo_actual."""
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
from app.models.rancho import Rancho
from app.models.usuario import Usuario

_contexto = CryptContext(schemes=['bcrypt'], deprecated='auto')

NOMBRE_COOKIE_SESION = 'oviapp_sesion'
NOMBRE_COOKIE_RANCHO_ACTIVO = 'oviapp_rancho_activo'
DURACION_SESION_SEGUNDOS = 60 * 60 * 24 * 7  # 7 dias
ROLES_MULTI_RANCHO = ('asociacion', 'tecnico')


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


def _firmar_carga(carga: dict) -> str:
    """Serializa y firma un diccionario en formato base64url.hmac_sha256."""
    datos_b64 = base64.urlsafe_b64encode(
        json.dumps(carga, separators=(',', ':')).encode('utf-8')
    ).decode('ascii')
    firma = hmac.new(_clave_firma(), datos_b64.encode('ascii'), hashlib.sha256).hexdigest()
    return f'{datos_b64}.{firma}'


def _verificar_carga(token: str | None) -> dict | None:
    """Verifica firma HMAC-SHA256 y expiracion de un token firmado."""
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
    return carga


def crear_cookie_sesion(usuario_id: uuid.UUID | str, rol: str) -> str:
    """Genera un token firmado con HMAC-SHA256 para guardar la sesion en cookie."""
    return _firmar_carga({
        'uid': str(usuario_id),
        'rol': rol,
        'exp': int(time.time()) + DURACION_SESION_SEGUNDOS,
    })


def leer_cookie_sesion(token: str | None) -> dict | None:
    """Valida la firma y vigencia del token de cookie de sesion; devuelve el payload o None."""
    carga = _verificar_carga(token)
    if not carga or 'uid' not in carga:
        return None
    return carga


def crear_cookie_rancho_activo(usuario_id: uuid.UUID | str, rancho_id: uuid.UUID | str) -> str:
    """Genera un token firmado vinculando al usuario multi-rancho con su rancho activo."""
    return _firmar_carga({
        'uid': str(usuario_id),
        'rid': str(rancho_id),
        'exp': int(time.time()) + DURACION_SESION_SEGUNDOS,
    })


def leer_cookie_rancho_activo(token: str | None, usuario_id: uuid.UUID | str) -> uuid.UUID | None:
    """Valida la cookie firmada de rancho activo y verifica que pertenezca al usuario."""
    carga = _verificar_carga(token)
    if not carga or str(carga.get('uid')) != str(usuario_id):
        return None
    try:
        return uuid.UUID(str(carga.get('rid')))
    except (ValueError, TypeError):
        return None


def resolver_contexto_rancho(
    request: Request,
    db: Session,
    usuario: Usuario,
) -> tuple[Rancho | None, list[Rancho]]:
    """Resuelve (rancho_activo, ranchos_disponibles) validando permisos en servidor.

    - productor / trabajador: siempre ven unicamente su propio rancho asignado.
    - asociacion / tecnico: ven los ranchos afiliados a su asociacion y pueden alternar
      el rancho activo mediante cookie firmada verificada contra su asociacion.
    """
    if usuario.rol not in ROLES_MULTI_RANCHO:
        if usuario.rancho_id is None:
            ranchos: list[Rancho] = []
        else:
            propio = db.query(Rancho).filter(
                Rancho.rancho_id == usuario.rancho_id,
                Rancho.activo.is_(True),
            ).first()
            ranchos = [propio] if propio is not None else []
        activo = ranchos[0] if ranchos else None
        request.state.ranchos_disponibles = ranchos
        request.state.rancho_activo = activo
        return activo, ranchos

    # Roles multi-rancho: asociacion / tecnico
    if usuario.asociacion_id is None:
        ranchos = []
    else:
        ranchos = (
            db.query(Rancho)
            .filter(
                Rancho.asociacion_id == usuario.asociacion_id,
                Rancho.activo.is_(True),
            )
            .order_by(Rancho.nombre.asc())
            .all()
        )

    rancho_seleccionado: Rancho | None = None
    cookie_rancho = request.cookies.get(NOMBRE_COOKIE_RANCHO_ACTIVO)
    rancho_id_cookie = leer_cookie_rancho_activo(cookie_rancho, usuario.usuario_id)
    if rancho_id_cookie is not None:
        for r in ranchos:
            if r.rancho_id == rancho_id_cookie:
                rancho_seleccionado = r
                break

    if rancho_seleccionado is None and ranchos:
        rancho_seleccionado = ranchos[0]

    request.state.ranchos_disponibles = ranchos
    request.state.rancho_activo = rancho_seleccionado
    return rancho_seleccionado, ranchos


def _buscar_usuario_desde_request(request: Request, db: Session) -> Usuario | None:
    """Obtiene el Usuario activo desde la cookie firmada y puebla request.state."""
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
    if usuario is not None:
        request.state.usuario = usuario
        resolver_contexto_rancho(request, db, usuario)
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


def rancho_activo_actual(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
) -> Rancho | None:
    """Dependencia FastAPI: devuelve el Rancho activo del usuario (propio o seleccionado)."""
    activo, _ = resolver_contexto_rancho(request, db, usuario)
    return activo


def requiere_rancho_activo(
    rancho: Rancho | None = Depends(rancho_activo_actual),
) -> Rancho:
    """Dependencia FastAPI: exige que exista un rancho activo valido para operar."""
    if rancho is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='No hay un rancho activo asignado o afiliado a tu cuenta.',
        )
    return rancho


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


PERMISOS_RAMA_VALIDOS = ('ver', 'capturar', 'editar', 'exportar')


def tiene_permiso(usuario: Usuario, permiso: str) -> bool:
    """Verifica en el servidor si el usuario posee el permiso solicitado.

    - productor: siempre tiene todos los permisos sobre su rancho.
    - trabajador (cuenta rama): depende de los permisos configurados por el dueno.
    - asociacion / tecnico: conservan sus facultades de consulta/correccion.
    """
    if permiso not in PERMISOS_RAMA_VALIDOS:
        return False
    if usuario.rol == 'productor':
        return True
    if usuario.rol == 'trabajador':
        return bool(getattr(usuario, f'permiso_{permiso}', False))
    return bool(getattr(usuario, f'permiso_{permiso}', True))


def requiere_permiso(permiso: str):
    """Dependencia FastAPI que exige un permiso granular (ver, capturar, editar, exportar).

    Devuelve HTTP 403 Forbidden si un trabajador intenta una accion no autorizada por el dueno.
    """
    def _verificar_permiso(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if not tiene_permiso(usuario, permiso):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f'Tu cuenta no tiene permiso para {permiso} en este rancho.',
            )
        return usuario

    return _verificar_permiso
