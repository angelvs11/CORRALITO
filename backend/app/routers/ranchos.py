"""Rutas HTML ('Mi rancho') y API JSON para alta y administracion de ranchos (CORE-03)."""
import uuid
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import usuario_actual
from app.models.usuario import Usuario
from app.schemas.rancho import RanchoEntrada, RanchoSalida
from app.services.rancho_service import (
    ErrorRancho,
    PermisoRanchoDenegado,
    actualizar_rancho_productor,
    crear_rancho_para_productor,
    listar_asociaciones,
    listar_ranchos_usuario,
    obtener_rancho_autorizado,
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
        raise ErrorRancho('La asociacion seleccionada no es valida.') from exc


# --- Pantalla HTML mobile-first: "Mi rancho" ---


@router.get('/ranchos/mi-rancho')
def pantalla_mi_rancho(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Muestra la pantalla 'Mi rancho': solo el rancho propio para productor/trabajador."""
    ranchos = listar_ranchos_usuario(db, usuario)
    rancho_propio = ranchos[0] if ranchos else None
    asociaciones = listar_asociaciones(db)

    form = {
        'nombre': rancho_propio.nombre if rancho_propio else '',
        'domicilio': (rancho_propio.domicilio or '') if rancho_propio else '',
        'municipio': (rancho_propio.municipio or '') if rancho_propio else '',
        'estado_geografico': (rancho_propio.estado_geografico or '') if rancho_propio else '',
        'propietario': (
            (rancho_propio.propietario or usuario.nombre)
            if rancho_propio
            else (usuario.nombre if usuario.rol == 'productor' else '')
        ),
        'asociacion_id': str(rancho_propio.asociacion_id) if (rancho_propio and rancho_propio.asociacion_id) else '',
        'dias_destete': str(rancho_propio.dias_destete) if rancho_propio else '75',
    }

    return plantillas.TemplateResponse(
        request,
        'ranchos/mi_rancho.html',
        {
            'usuario': usuario,
            'seccion_activa': 'mi_rancho',
            'rancho': rancho_propio,
            'ranchos_lista': ranchos,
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
    db: Session = Depends(get_db),
):
    """Crea o actualiza el rancho propio del productor desde la pantalla 'Mi rancho'."""
    datos = await _leer_datos_formulario(request)
    asociaciones = listar_asociaciones(db)
    ranchos = listar_ranchos_usuario(db, usuario)
    rancho_propio = ranchos[0] if ranchos else None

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

        if rancho_propio is None:
            rancho_propio = crear_rancho_para_productor(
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
            rancho_propio = actualizar_rancho_productor(
                db=db,
                usuario=usuario,
                rancho_id=rancho_propio.rancho_id,
                nombre=nombre,
                domicilio=domicilio,
                municipio=municipio,
                estado_geografico=estado_geografico,
                propietario=propietario,
                asociacion_id=asociacion_uuid,
                dias_destete=dias_destete,
            )
            aviso = 'Los datos de tu rancho se actualizaron correctamente.'

        form['asociacion_id'] = str(rancho_propio.asociacion_id) if rancho_propio.asociacion_id else ''
        return plantillas.TemplateResponse(
            request,
            'ranchos/mi_rancho.html',
            {
                'usuario': usuario,
                'seccion_activa': 'mi_rancho',
                'rancho': rancho_propio,
                'ranchos_lista': [rancho_propio],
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
                'rancho': rancho_propio,
                'ranchos_lista': ranchos,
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
                'rancho': rancho_propio,
                'ranchos_lista': ranchos,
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
    """Lista los ranchos autorizados para el usuario en sesion (solo el suyo si es productor)."""
    return listar_ranchos_usuario(db, usuario)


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
    """Devuelve el detalle de un rancho si pertenece al usuario (403 si es de otro productor)."""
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
