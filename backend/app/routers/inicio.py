"""Pagina de inicio: panel de reportes del rancho activo (IND-06), protegida por sesion."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import resolver_contexto_rancho, usuario_actual
from app.models.usuario import Usuario
from app.services.panel import armar_panel, rutas_de_la_app
from app.services.rancho_service import obtener_resumen_rancho

router = APIRouter()


@router.get('/')
def inicio(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Primera pantalla despues del login: tarjetas de resumen del rancho activo.

    El rancho activo y los ranchos visibles se validan en el servidor con
    ``resolver_contexto_rancho`` (productor: solo su rancho; asociacion/tecnico:
    sus ranchos afiliados, cada uno por separado).
    """
    rancho_activo, ranchos = resolver_contexto_rancho(request, db, usuario)
    panel = armar_panel(db, usuario, rancho_activo, ranchos, rutas_de_la_app(request.app))
    resumen = obtener_resumen_rancho(db, rancho_activo) if rancho_activo is not None else None
    return plantillas.TemplateResponse(
        request,
        'inicio/inicio.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inicio',
            'rancho_activo': rancho_activo,
            'ranchos_disponibles': ranchos,
            'panel': panel,
            'resumen': resumen,
        },
    )
