"""Pantalla y API "Revisar para desecho": vientres improductivos y malas madres (IND-04)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import requiere_permiso, requiere_rancho_activo
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.desecho import DesechoSalida
from app.services.desecho import ETIQUETAS_MOTIVO, alertas_desecho, contar_por_tipo

router = APIRouter()


@router.get('/desecho')
def revisar_para_desecho_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Vista mobile-first con las hembras a revisar y el motivo de cada una."""
    hembras = alertas_desecho(db, rancho)
    return plantillas.TemplateResponse(
        request,
        'desecho/revisar.html',
        {
            'usuario': usuario,
            'seccion_activa': 'desecho',
            'rancho_activo': rancho,
            'hembras': hembras,
            'conteo': contar_por_tipo(hembras),
            'etiquetas_motivo': ETIQUETAS_MOTIVO,
        },
    )


@router.get('/api/desecho', response_model=DesechoSalida)
def api_revisar_para_desecho(
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Lista de desecho del rancho activo con los totales por motivo."""
    hembras = alertas_desecho(db, rancho)
    return {**contar_por_tipo(hembras), 'hembras': hembras}
