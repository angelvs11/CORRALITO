"""Pagina de inicio protegida por sesion con datos del rancho activo."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import rancho_activo_actual, usuario_actual
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.services.desecho import alertas_desecho
from app.services.rancho_service import obtener_resumen_rancho

router = APIRouter()


@router.get('/')
def inicio(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    rancho_activo: Rancho | None = Depends(rancho_activo_actual),
    db: Session = Depends(get_db),
):
    """Pantalla principal: muestra el resumen (animales, partos y pesajes) del rancho activo."""
    resumen = obtener_resumen_rancho(db, rancho_activo) if rancho_activo is not None else None
    # IND-04: contador de hembras para revisar desecho
    por_desechar = len(alertas_desecho(db, rancho_activo)) if rancho_activo is not None else None
    return plantillas.TemplateResponse(
        request,
        'inicio/inicio.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inicio',
            'rancho_activo': rancho_activo,
            'resumen': resumen,
            'por_desechar': por_desechar,
        },
    )
