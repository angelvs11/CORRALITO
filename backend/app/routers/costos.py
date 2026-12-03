"""Pantalla y API de costos de alimentacion, ingresos y utilidad del rancho (IND-05)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import requiere_permiso, requiere_rancho_activo
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.costos import CostosSalida
from app.services.costos import CATEGORIAS_EXCEL, formulas_del_rancho, resumen_costos

router = APIRouter()


def _texto(params, nombre: str) -> str:
    """Valor del parametro sin espacios ('' si no viene)."""
    return (params.get(nombre) or '').strip()


def _leer_filtros(request: Request) -> dict:
    """Lee periodo, vientres, otros costos y la formula de cada categoria del query string.

    Lanza ValueError con un mensaje para el productor si algun dato no es valido.
    """
    params = request.query_params
    filtros = {'desde': None, 'hasta': None, 'vientres': None, 'otros_costos': None, 'formulas': {}}
    try:
        for campo in ('desde', 'hasta'):
            if _texto(params, campo):
                filtros[campo] = date.fromisoformat(_texto(params, campo))
        if _texto(params, 'vientres'):
            filtros['vientres'] = int(_texto(params, 'vientres'))
        if _texto(params, 'otros_costos'):
            filtros['otros_costos'] = float(_texto(params, 'otros_costos').replace(',', ''))
        for clave in CATEGORIAS_EXCEL:
            if _texto(params, f'formula_{clave}'):
                filtros['formulas'][clave] = uuid.UUID(_texto(params, f'formula_{clave}'))
    except ValueError as exc:
        raise ValueError('Revisa los filtros: fechas AAAA-MM-DD, vientres y costos con numeros.') from exc
    if (filtros['vientres'] or 0) < 0 or (filtros['otros_costos'] or 0) < 0:
        raise ValueError('Vientres y otros costos no pueden ser negativos.')
    return filtros


@router.get('/costos')
def costos_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Vista mobile-first con el costo de alimentacion, los ingresos y la utilidad."""
    error = None
    try:
        filtros = _leer_filtros(request)
        resumen = resumen_costos(db, rancho, **filtros)
    except ValueError as exc:
        # Si un filtro viene mal, se avisa y se muestra el resumen por omision
        error, filtros = str(exc), {'formulas': {}}
        resumen = resumen_costos(db, rancho)
    return plantillas.TemplateResponse(
        request,
        'costos/resumen.html',
        {
            'usuario': usuario,
            'seccion_activa': 'costos',
            'rancho_activo': rancho,
            'r': resumen,
            'error': error,
            'otros_costos_form': _texto(request.query_params, 'otros_costos') if not error else '',
            'formulas': formulas_del_rancho(db, rancho.rancho_id),
            'formulas_elegidas': {k: str(v) for k, v in filtros['formulas'].items()},
        },
    )


@router.get('/api/costos', response_model=CostosSalida)
def api_costos(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Costos, ingresos y utilidad del rancho activo (mismos filtros que la pantalla)."""
    try:
        return resumen_costos(db, rancho, **_leer_filtros(request))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
