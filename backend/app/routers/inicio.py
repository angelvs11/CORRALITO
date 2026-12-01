"""Pagina de inicio protegida por sesion."""
from fastapi import APIRouter, Depends, Request

from app.core.plantillas import plantillas
from app.core.security import usuario_actual
from app.models.usuario import Usuario

router = APIRouter()


@router.get('/')
def inicio(request: Request, usuario: Usuario = Depends(usuario_actual)):
    """Pantalla principal: exige sesion activa y muestra el menu del usuario."""
    return plantillas.TemplateResponse(
        request,
        'inicio/inicio.html',
        {'usuario': usuario, 'seccion_activa': 'inicio'},
    )
