"""Rutas HTML y API JSON de ranchos, selector de rancho activo y resumen operativo (CORE-03 / CORE-04)."""
import uuid
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import (
    DURACION_SESION_SEGUNDOS,
    NOMBRE_COOKIE_RANCHO_ACTIVO,
    ROLES_MULTI_RANCHO,
    crear_cookie_rancho_activo,
    rancho_activo_actual,
    requiere_rancho_activo,
    usuario_actual,
)
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.rancho import (
    RanchoEntrada,
    RanchoSalida,
    ResumenRanchoSalida,
    SeleccionarRanchoEntrada,
)
from app.services.rancho_service import (
    ErrorRancho,
    PermisoRanchoDenegado,
    RanchoNoEncontrado,
    actualizar_rancho_productor,
    crear_rancho_para_productor,
    listar_asociaciones,
    listar_ranchos_usuario,
    obtener_rancho_autorizado,
    obtener_resumen_rancho,
    validar_seleccion_rancho_activo,
)

router = APIRouter()


async def _leer_datos_formulario(request: Request) -> dict[str, str]:
    """Extrae los campos enviados por un formulario HTML urlencoded."""
    cuerpo = (await request.body()).decode('utf-8')
    parsed = parse_qs(cuerpo, keep_blank_values=True)
    return {clave: valores[0] if valores else '' for clave, valores in parsed.items()}


def _parsear_uuid_opcional(valor: str | None) -> uuid.UUID | None:
    limpio = (valor or '').strip()
    if not limpio:
        return None
    try:
        return uuid.UUID(limpio)
    except ValueError as exc:
        raise ErrorRancho('El identificador seleccionado no es valido.') from exc


def _establecer_cookie_rancho(response: Response, usuario: Usuario, rancho: Rancho) -> None:
    """Guarda la cookie firmada con el rancho activo del usuario multi-rancho."""
    token = crear_cookie_rancho_activo(usuario.usuario_id, rancho.rancho_id)
    response.set_cookie(
        key=NOMBRE_COOKIE_RANCHO_ACTIVO,
        value=token,
        max_age=DURACION_SESION_SEGUNDOS,
        httponly=True,
        samesite='lax',
    )


def _sanitizar_destino(siguiente: str | None) -> str:
    """Permite solo redirecciones internas relativas (evita open redirect)."""
    ruta = (siguiente or '').strip()
    if not ruta or not ruta.startswith('/') or ruta.startswith('//'):
        return '/'
    return ruta


# --- Selector de rancho activo en el menu (roles asociacion / tecnico) ---


@router.post('/ranchos/seleccionar')
async def seleccionar_rancho_activo_web(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Cambia el rancho activo desde el selector del menu sin cerrar sesion.

    Valida en el servidor que el usuario tenga rol asociacion/tecnico y que el rancho
    este afiliado a su asociacion.
    """
    datos = await _leer_datos_formulario(request)
    rancho_id_str = datos.get('rancho_id', '').strip()
    destino = _sanitizar_destino(datos.get('siguiente', '/'))

    try:
        rancho_uuid = uuid.UUID(rancho_id_str)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='El rancho seleccionado no es valido.',
        ) from exc

    try:
        rancho = validar_seleccion_rancho_activo(db, usuario, rancho_uuid)
    except PermisoRanchoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RanchoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    respuesta = RedirectResponse(url=destino, status_code=status.HTTP_303_SEE_OTHER)
    _establecer_cookie_rancho(respuesta, usuario, rancho)
    return respuesta


# --- Pantalla HTML mobile-first: "Mi rancho" / "Rancho activo" ---


@router.get('/ranchos/mi-rancho')
def pantalla_mi_rancho(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    rancho_activo: Rancho | None = Depends(rancho_activo_actual),
    db: Session = Depends(get_db),
):
    """Muestra 'Mi rancho' (productor/trabajador) o el rancho activo y afiliados (asociacion/tecnico)."""
    ranchos = listar_ranchos_usuario(db, usuario)
    asociaciones = listar_asociaciones(db)
    resumen = obtener_resumen_rancho(db, rancho_activo) if rancho_activo is not None else None

    form = {
        'nombre': rancho_activo.nombre if rancho_activo else '',
        'domicilio': (rancho_activo.domicilio or '') if rancho_activo else '',
        'municipio': (rancho_activo.municipio or '') if rancho_activo else '',
        'estado_geografico': (rancho_activo.estado_geografico or '') if rancho_activo else '',
        'propietario': (
            (rancho_activo.propietario or usuario.nombre)
            if rancho_activo
            else (usuario.nombre if usuario.rol == 'productor' else '')
        ),
        'asociacion_id': str(rancho_activo.asociacion_id) if (rancho_activo and rancho_activo.asociacion_id) else '',
        'dias_destete': str(rancho_activo.dias_destete) if rancho_activo else '75',
    }

    return plantillas.TemplateResponse(
        request,
        'ranchos/mi_rancho.html',
        {
            'usuario': usuario,
            'seccion_activa': 'mi_rancho',
            'rancho': rancho_activo,
            'rancho_activo': rancho_activo,
            'ranchos_disponibles': ranchos,
            'ranchos_lista': ranchos,
            'resumen': resumen,
            'asociaciones': asociaciones,
            'form': form,
            'error': None,
            'mensaje': None,
        },
    )


@router.post('/ranchos/mi-rancho')
async def guardar_mi_rancho(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    rancho_activo: Rancho | None = Depends(rancho_activo_actual),
    db: Session = Depends(get_db),
):
    """Crea o actualiza el rancho propio del productor desde la pantalla 'Mi rancho'."""
    datos = await _leer_datos_formulario(request)
    asociaciones = listar_asociaciones(db)
    ranchos = listar_ranchos_usuario(db, usuario)
    resumen = obtener_resumen_rancho(db, rancho_activo) if rancho_activo is not None else None

    nombre = datos.get('nombre', '')
    domicilio = datos.get('domicilio', '')
    municipio = datos.get('municipio', '')
    estado_geografico = datos.get('estado_geografico', '')
    propietario = datos.get('propietario', '')
    asociacion_str = datos.get('asociacion_id', '')
    dias_destete_str = datos.get('dias_destete', '75')

    form = {
        'nombre': nombre,
        'domicilio': domicilio,
        'municipio': municipio,
        'estado_geografico': estado_geografico,
        'propietario': propietario,
        'asociacion_id': asociacion_str,
        'dias_destete': dias_destete_str,
    }

    try:
        try:
            dias_destete = int(dias_destete_str)
        except ValueError as exc:
            raise ErrorRancho('Los dias de destete deben ser un numero entero.') from exc

        asociacion_uuid = _parsear_uuid_opcional(asociacion_str)

        if rancho_activo is None:
            rancho_activo = crear_rancho_para_productor(
                db=db,
                usuario=usuario,
                nombre=nombre,
                domicilio=domicilio,
                municipio=municipio,
                estado_geografico=estado_geografico,
                propietario=propietario,
                asociacion_id=asociacion_uuid,
                dias_destete=dias_destete,
            )
            aviso = 'Tu rancho ha sido dado de alta correctamente.'
        else:
            rancho_activo = actualizar_rancho_productor(
                db=db,
                usuario=usuario,
                rancho_id=rancho_activo.rancho_id,
                nombre=nombre,
                domicilio=domicilio,
                municipio=municipio,
                estado_geografico=estado_geografico,
                propietario=propietario,
                asociacion_id=asociacion_uuid,
                dias_destete=dias_destete,
            )
            aviso = 'Los datos de tu rancho se actualizaron correctamente.'

        form['asociacion_id'] = str(rancho_activo.asociacion_id) if rancho_activo.asociacion_id else ''
        resumen = obtener_resumen_rancho(db, rancho_activo)
        return plantillas.TemplateResponse(
            request,
            'ranchos/mi_rancho.html',
            {
                'usuario': usuario,
                'seccion_activa': 'mi_rancho',
                'rancho': rancho_activo,
                'rancho_activo': rancho_activo,
                'ranchos_disponibles': [rancho_activo],
                'ranchos_lista': [rancho_activo],
                'resumen': resumen,
                'asociaciones': asociaciones,
                'form': form,
                'error': None,
                'mensaje': aviso,
            },
        )
    except PermisoRanchoDenegado as exc:
        return plantillas.TemplateResponse(
            request,
            'ranchos/mi_rancho.html',
            {
                'usuario': usuario,
                'seccion_activa': 'mi_rancho',
                'rancho': rancho_activo,
                'rancho_activo': rancho_activo,
                'ranchos_disponibles': ranchos,
                'ranchos_lista': ranchos,
                'resumen': resumen,
                'asociaciones': asociaciones,
                'form': form,
                'error': str(exc),
                'mensaje': None,
            },
            status_code=status.HTTP_403_FORBIDDEN,
        )
    except ErrorRancho as exc:
        return plantillas.TemplateResponse(
            request,
            'ranchos/mi_rancho.html',
            {
                'usuario': usuario,
                'seccion_activa': 'mi_rancho',
                'rancho': rancho_activo,
                'rancho_activo': rancho_activo,
                'ranchos_disponibles': ranchos,
                'ranchos_lista': ranchos,
                'resumen': resumen,
                'asociaciones': asociaciones,
                'form': form,
                'error': str(exc),
                'mensaje': None,
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )


# --- Endpoints API JSON (/api/ranchos) ---


@router.get('/api/ranchos', response_model=list[RanchoSalida])
def api_listar_ranchos(
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Lista los ranchos autorizados para el usuario (propio o afiliados a su asociacion)."""
    return listar_ranchos_usuario(db, usuario)


@router.get('/api/ranchos/activo', response_model=RanchoSalida)
def api_obtener_rancho_activo(
    rancho: Rancho = Depends(requiere_rancho_activo),
):
    """Devuelve el rancho activo actual del usuario en sesion."""
    return rancho


@router.post('/api/ranchos/activo', response_model=RanchoSalida)
def api_seleccionar_rancho_activo(
    entrada: SeleccionarRanchoEntrada,
    response: Response,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Cambia el rancho activo en sesion (validando rol asociacion/tecnico y afiliacion)."""
    try:
        rancho = validar_seleccion_rancho_activo(db, usuario, entrada.rancho_id)
    except PermisoRanchoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RanchoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    _establecer_cookie_rancho(response, usuario, rancho)
    return rancho


@router.get('/api/ranchos/activo/resumen', response_model=ResumenRanchoSalida)
def api_resumen_rancho_activo(
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Devuelve los datos, animales, partos y pesajes del rancho activo actual."""
    return obtener_resumen_rancho(db, rancho)


@router.post('/api/ranchos', response_model=RanchoSalida, status_code=status.HTTP_201_CREATED)
def api_crear_rancho(
    entrada: RanchoEntrada,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Da de alta el rancho unico de un productor."""
    try:
        return crear_rancho_para_productor(
            db=db,
            usuario=usuario,
            nombre=entrada.nombre,
            domicilio=entrada.domicilio,
            municipio=entrada.municipio,
            estado_geografico=entrada.estado_geografico,
            propietario=entrada.propietario,
            asociacion_id=entrada.asociacion_id,
            dias_destete=entrada.dias_destete,
        )
    except PermisoRanchoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorRancho as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get('/api/ranchos/{rancho_id}', response_model=RanchoSalida)
def api_obtener_rancho(
    rancho_id: uuid.UUID,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Devuelve el detalle de un rancho si esta autorizado para el usuario."""
    try:
        rancho = obtener_rancho_autorizado(db, usuario, rancho_id)
    except PermisoRanchoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if rancho is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Rancho no encontrado.')
    return rancho


@router.put('/api/ranchos/{rancho_id}', response_model=RanchoSalida)
def api_actualizar_rancho(
    rancho_id: uuid.UUID,
    entrada: RanchoEntrada,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Edita el rancho del productor autenticado (403 si intenta editar el de otro)."""
    try:
        return actualizar_rancho_productor(
            db=db,
            usuario=usuario,
            rancho_id=rancho_id,
            nombre=entrada.nombre,
            domicilio=entrada.domicilio,
            municipio=entrada.municipio,
            estado_geografico=entrada.estado_geografico,
            propietario=entrada.propietario,
            asociacion_id=entrada.asociacion_id,
            dias_destete=entrada.dias_destete,
        )
    except PermisoRanchoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorRancho as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
