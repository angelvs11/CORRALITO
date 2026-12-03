"""Pantalla de detalle de indicadores reproductivos (IND-01), enlazada desde el panel IND-06."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import resolver_contexto_rancho, usuario_actual
from app.models.usuario import Usuario
from app.services.indicadores import a_porcentaje
from app.services.panel import animales_del_rancho, indicadores_del_rancho

router = APIRouter()


@router.get('/indicadores')
def indicadores_web(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Detalle de % prenez, % partos, prolificidad y crias al destete del rancho activo."""
    rancho, ranchos = resolver_contexto_rancho(request, db, usuario)
    datos = None
    if rancho is not None:
        animales = animales_del_rancho(db, rancho.rancho_id)
        datos = indicadores_del_rancho(db, rancho, animales, date.today()) if animales else None
    return plantillas.TemplateResponse(
        request,
        'indicadores/detalle.html',
        {
            'usuario': usuario,
            'seccion_activa': 'reportes',
            'rancho_activo': rancho,
            'ranchos_disponibles': ranchos,
            'datos': datos,
            'pct': a_porcentaje,
        },
    )
