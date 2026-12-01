"""Rutas HTML y API JSON de registro, inicio y cierre de sesion."""
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import (
    DURACION_SESION_SEGUNDOS,
    NOMBRE_COOKIE_RANCHO_ACTIVO,
    NOMBRE_COOKIE_SESION,
    crear_cookie_sesion,
    usuario_actual,
    usuario_opcional,
)
from app.models.usuario import ROLES, Usuario
from app.schemas.auth import LoginEntrada, RegistroEntrada, UsuarioSalida
from app.services.auth_service import (
    ErrorAutenticacion,
    autenticar_usuario,
    registrar_usuario,
)

router = APIRouter()


def _establecer_cookie(response: Response, usuario: Usuario) -> None:
    """Guarda la cookie firmada HttpOnly en la respuesta."""
    token = crear_cookie_sesion(usuario.usuario_id, usuario.rol)
    response.set_cookie(
        key=NOMBRE_COOKIE_SESION,
        value=token,
        max_age=DURACION_SESION_SEGUNDOS,
        httponly=True,
        samesite='lax',
    )


async def _leer_datos_formulario(request: Request) -> dict[str, str]:
    """Extrae campos de un formulario HTML urlencoded sin fallar si falta multipart."""
    cuerpo = (await request.body()).decode('utf-8')
    parsed = parse_qs(cuerpo, keep_blank_values=True)
    return {clave: valores[0] if valores else '' for clave, valores in parsed.items()}


# --- Pantallas HTML mobile-first ---


@router.get('/auth/login')
def pantalla_login(
    request: Request,
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """Muestra la pantalla mobile-first de inicio de sesion."""
    if usuario is not None:
        return RedirectResponse(url='/', status_code=status.HTTP_303_SEE_OTHER)
    return plantillas.TemplateResponse(
        request,
        'auth/login.html',
        {'usuario': None, 'error': None, 'correo': ''},
    )


@router.post('/auth/login')
async def procesar_login(
    request: Request,
    db: Session = Depends(get_db),
):
    """Procesa el formulario de login, firma la cookie y redirige al menu principal."""
    datos = await _leer_datos_formulario(request)
    correo = datos.get('correo', '')
    contrasena = datos.get('contrasena', '')

    usuario = autenticar_usuario(db, correo=correo, contrasena=contrasena)
    if usuario is None:
        return plantillas.TemplateResponse(
            request,
            'auth/login.html',
            {
                'usuario': None,
                'error': 'Correo o contrasena incorrectos.',
                'correo': correo,
            },
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    respuesta = RedirectResponse(url='/', status_code=status.HTTP_303_SEE_OTHER)
    _establecer_cookie(respuesta, usuario)
    return respuesta


@router.get('/auth/registro')
def pantalla_registro(
    request: Request,
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """Muestra la pantalla mobile-first para registrar una cuenta nueva."""
    if usuario is not None:
        return RedirectResponse(url='/', status_code=status.HTTP_303_SEE_OTHER)
    return plantillas.TemplateResponse(
        request,
        'auth/registro.html',
        {
            'usuario': None,
            'roles': ROLES,
            'error': None,
            'form': {'nombre': '', 'correo': '', 'rol': 'productor', 'nombre_rancho': ''},
        },
    )


@router.post('/auth/registro')
async def procesar_registro(
    request: Request,
    db: Session = Depends(get_db),
):
    """Registra un usuario nuevo con contrasena bcrypt e inicia su sesion."""
    datos = await _leer_datos_formulario(request)
    nombre = datos.get('nombre', '')
    correo = datos.get('correo', '')
    contrasena = datos.get('contrasena', '')
    rol = datos.get('rol', 'productor')
    nombre_rancho = datos.get('nombre_rancho', '')

    try:
        usuario = registrar_usuario(
            db,
            nombre=nombre,
            correo=correo,
            contrasena=contrasena,
            rol=rol,
            nombre_rancho=nombre_rancho or None,
        )
    except ErrorAutenticacion as exc:
        return plantillas.TemplateResponse(
            request,
            'auth/registro.html',
            {
                'usuario': None,
                'roles': ROLES,
                'error': str(exc),
                'form': {
                    'nombre': nombre,
                    'correo': correo,
                    'rol': rol,
                    'nombre_rancho': nombre_rancho,
                },
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    respuesta = RedirectResponse(url='/', status_code=status.HTTP_303_SEE_OTHER)
    _establecer_cookie(respuesta, usuario)
    return respuesta


@router.post('/auth/logout')
@router.get('/auth/logout')
def cerrar_sesion():
    """Borra la cookie de sesion y redirige al login."""
    respuesta = RedirectResponse(url='/auth/login', status_code=status.HTTP_303_SEE_OTHER)
    respuesta.delete_cookie(key=NOMBRE_COOKIE_SESION)
    respuesta.delete_cookie(key=NOMBRE_COOKIE_RANCHO_ACTIVO)
    return respuesta


# --- Endpoints API JSON ---


@router.post('/api/auth/login', response_model=UsuarioSalida)
def api_login(
    entrada: LoginEntrada,
    response: Response,
    db: Session = Depends(get_db),
):
    """Inicia sesion via JSON y establece la cookie firmada."""
    usuario = autenticar_usuario(db, correo=entrada.correo, contrasena=entrada.contrasena)
    if usuario is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Credenciales invalidas',
        )
    _establecer_cookie(response, usuario)
    return usuario


@router.post('/api/auth/registro', response_model=UsuarioSalida, status_code=status.HTTP_201_CREATED)
def api_registro(
    entrada: RegistroEntrada,
    response: Response,
    db: Session = Depends(get_db),
):
    """Registra usuario via JSON con contrasena hasheada."""
    try:
        usuario = registrar_usuario(
            db,
            nombre=entrada.nombre,
            correo=entrada.correo,
            contrasena=entrada.contrasena,
            rol=entrada.rol,
            nombre_rancho=entrada.nombre_rancho,
        )
    except ErrorAutenticacion as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    _establecer_cookie(response, usuario)
    return usuario


@router.post('/api/auth/logout')
def api_logout(response: Response):
    """Cierra sesion via API eliminando la cookie."""
    response.delete_cookie(key=NOMBRE_COOKIE_SESION)
    response.delete_cookie(key=NOMBRE_COOKIE_RANCHO_ACTIVO)
    return {'ok': True}


@router.get('/api/auth/yo', response_model=UsuarioSalida)
def api_usuario_actual(usuario: Usuario = Depends(usuario_actual)):
    """Devuelve los datos del usuario autenticado actualmente."""
    return usuario
