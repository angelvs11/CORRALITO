"""Destetes (DES-01): alerta a los 75 dias (configurable por rancho) y
confirmacion que cambia el estado y la dieta de la madre."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import usuario_actual
from app.models.nacimiento import Nacimiento
from app.models.usuario import Usuario
from app.schemas.destetes import ConfirmarDesteteEntrada
from app.services.destetes import DIAS_AVISO, ErrorDestete, alertas_destete, confirmar_destete
from app.services.fechas import hoy_mx
from app.services.rancho_actual import (
    exigir_rol,
    obtener_del_rancho,
    ranchos_del_usuario,
    resolver_rancho,
)

router = APIRouter()

ROLES_CONFIRMAR = ('productor', 'trabajador', 'tecnico')


@router.get('/api/destetes/alertas')
def api_alertas(
    rancho_id: uuid.UUID | None = None,
    dias_aviso: int = Query(default=DIAS_AVISO, ge=0, le=60),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Partos pendientes de destete: vencidos, de hoy y de los proximos dias."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    return {
        'rancho_id': rancho.rancho_id,
        'dias_destete': rancho.dias_destete,
        'alertas': alertas_destete(db, rancho, hoy_mx(), dias_aviso),
    }


@router.post('/api/destetes/{nacimiento_id}/confirmar')
def api_confirmar(
    nacimiento_id: uuid.UUID,
    entrada: ConfirmarDesteteEntrada | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Confirma el destete: la madre pasa de Lactancia a Mantenimiento y cambia su dieta."""
    exigir_rol(usuario, *ROLES_CONFIRMAR)
    nacimiento = obtener_del_rancho(db, Nacimiento, nacimiento_id, usuario)
    hoy = hoy_mx()
    fecha = entrada.fecha if entrada and entrada.fecha else hoy
    try:
        return confirmar_destete(db, nacimiento, fecha, hoy)
    except ErrorDestete as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def _pantalla(request, db, usuario, rancho, confirmado=None, error=None, codigo=200):
    """Pantalla de alertas de destete."""
    return plantillas.TemplateResponse(
        request, 'destetes/alertas.html',
        {
            'usuario': usuario,
            'rancho': rancho,
            'ranchos': ranchos_del_usuario(db, usuario),
            'alertas': alertas_destete(db, rancho, hoy_mx()),
            'puede_confirmar': usuario.rol in ROLES_CONFIRMAR,
            'hoy': hoy_mx(),
            'confirmado': confirmado,
            'error': error,
        },
        status_code=codigo)


@router.get('/destetes')
def pantalla_alertas(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Lista de destetes por hacer con boton para confirmar."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    return _pantalla(request, db, usuario, rancho)


@router.post('/destetes/{nacimiento_id}/confirmar')
async def confirmar_form(
    nacimiento_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Confirma el destete desde la pantalla y muestra el cambio de la madre."""
    exigir_rol(usuario, *ROLES_CONFIRMAR)
    nacimiento = obtener_del_rancho(db, Nacimiento, nacimiento_id, usuario)
    rancho = resolver_rancho(db, usuario, nacimiento.rancho_id)
    datos = await request.form()
    hoy = hoy_mx()
    try:
        texto = str(datos.get('fecha') or '').strip()
        fecha = date.fromisoformat(texto) if texto else hoy
        resultado = confirmar_destete(db, nacimiento, fecha, hoy)
    except ValueError as exc:  # ErrorDestete hereda de ValueError; tambien fecha mal escrita
        db.rollback()
        mensaje = str(exc) if isinstance(exc, ErrorDestete) else 'Fecha invalida.'
        return _pantalla(request, db, usuario, rancho, error=mensaje, codigo=400)
    return _pantalla(request, db, usuario, rancho, confirmado=resultado)

