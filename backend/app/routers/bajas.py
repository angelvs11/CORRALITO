"""Pantallas y API de bajas (muerte, venta, desecho) y alerta de mortalidad (IND-03)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import requiere_permiso, requiere_rancho_activo, tiene_permiso
from app.models.animal import Animal
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.baja import BajaEntrada, BajaSalida, MortalidadSalida
from app.services.bajas_service import (
    ETIQUETAS_TIPO,
    TIPOS_BAJA,
    ErrorBaja,
    asegurar_catalogo_motivos,
    contar_bajas_por_tipo,
    historial_bajas_animal,
    listar_bajas,
    mortalidad_al_nacimiento,
    registrar_baja,
)

router = APIRouter()


def _fecha_opcional(valor: str | None) -> date | None:
    """Convierte 'YYYY-MM-DD' en date; vacio o invalido regresa None."""
    try:
        return date.fromisoformat((valor or '').strip())
    except ValueError:
        return None


def _uuid_opcional(valor: str | None) -> uuid.UUID | None:
    """Convierte texto en UUID; vacio o invalido regresa None."""
    try:
        return uuid.UUID((valor or '').strip())
    except ValueError:
        return None


def _precio_opcional(valor: str | None) -> float | None:
    """Convierte el precio capturado en numero; vacio regresa None."""
    limpio = (valor or '').strip().replace(',', '').replace('$', '')
    if not limpio:
        return None
    try:
        return float(limpio)
    except ValueError as exc:
        raise ErrorBaja('El precio debe ser un numero (ej. 3500).') from exc


def _animales_activos(db: Session, rancho_id: uuid.UUID) -> list[Animal]:
    """Animales activos del rancho para el selector de la baja."""
    return db.query(Animal).filter(
        Animal.rancho_id == rancho_id, Animal.estado == 'activo',
    ).order_by(Animal.folio.asc()).all()


# --- Pantallas HTML mobile-first ---


@router.get('/bajas')
def lista_bajas_web(
    request: Request,
    tipo: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Vista "Bajas" con filtro por tipo y fechas y alerta de mortalidad."""
    filtro_tipo = (tipo or '').strip().lower()
    filtro_tipo = filtro_tipo if filtro_tipo in TIPOS_BAJA else ''
    fecha_desde, fecha_hasta = _fecha_opcional(desde), _fecha_opcional(hasta)
    bajas = listar_bajas(db, rancho.rancho_id, tipo=filtro_tipo, desde=fecha_desde, hasta=fecha_hasta)
    return plantillas.TemplateResponse(
        request,
        'bajas/lista.html',
        {
            'usuario': usuario,
            'seccion_activa': 'bajas',
            'rancho_activo': rancho,
            'bajas': bajas,
            'conteo': contar_bajas_por_tipo(db, rancho.rancho_id),
            'etiquetas_tipo': ETIQUETAS_TIPO,
            'filtro_tipo': filtro_tipo,
            'desde': fecha_desde.isoformat() if fecha_desde else '',
            'hasta': fecha_hasta.isoformat() if fecha_hasta else '',
            'mortalidad': mortalidad_al_nacimiento(db, rancho),
            'puede_capturar': tiene_permiso(usuario, 'capturar'),
        },
    )


def _pantalla_formulario(request, usuario, rancho, db, form, error=None, codigo=200):
    """Pinta el formulario de baja con los datos capturados y un error opcional."""
    return plantillas.TemplateResponse(
        request,
        'bajas/formulario.html',
        {
            'usuario': usuario,
            'seccion_activa': 'bajas',
            'rancho_activo': rancho,
            'animales': _animales_activos(db, rancho.rancho_id),
            'motivos': asegurar_catalogo_motivos(db),
            'etiquetas_tipo': ETIQUETAS_TIPO,
            'hoy': date.today().isoformat(),
            'form': form,
            'error': error,
        },
        status_code=codigo,
    )


@router.get('/bajas/nueva')
def pantalla_nueva_baja(
    request: Request,
    animal_id: str | None = None,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Formulario para dar de baja un animal (se puede llegar desde su ficha)."""
    form = {
        'animal_id': animal_id or '', 'tipo': 'muerto', 'fecha': date.today().isoformat(),
        'motivo_baja_id': '', 'detalle': '', 'precio': '', 'comprador': '',
    }
    return _pantalla_formulario(request, usuario, rancho, db, form)


@router.post('/bajas/nueva')
async def guardar_baja_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Guarda la baja y regresa a la ficha del animal (que ya no esta en inventario)."""
    datos = await request.form()
    form = {campo: str(datos.get(campo, '')) for campo in (
        'animal_id', 'tipo', 'fecha', 'motivo_baja_id', 'detalle', 'precio', 'comprador')}
    try:
        animal_id = _uuid_opcional(form['animal_id'])
        if animal_id is None:
            raise ErrorBaja('Elige el animal que se va a dar de baja.')
        registrar_baja(
            db,
            rancho_id=rancho.rancho_id,
            animal_id=animal_id,
            tipo=form['tipo'],
            fecha=_fecha_opcional(form['fecha']),
            motivo_baja_id=_uuid_opcional(form['motivo_baja_id']),
            detalle=form['detalle'],
            precio=_precio_opcional(form['precio']),
            comprador=form['comprador'],
            usuario_id=usuario.usuario_id,
        )
    except ErrorBaja as exc:
        return _pantalla_formulario(
            request, usuario, rancho, db, form, error=str(exc), codigo=status.HTTP_400_BAD_REQUEST)
    return RedirectResponse(url=f'/animales/{animal_id}', status_code=status.HTTP_303_SEE_OTHER)


# --- API JSON (/api/bajas) ---


@router.get('/api/bajas', response_model=list[BajaSalida])
def api_listar_bajas(
    tipo: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Lista las bajas del rancho activo con filtro por tipo y rango de fechas."""
    return listar_bajas(db, rancho.rancho_id, tipo=tipo, desde=desde, hasta=hasta)


@router.post('/api/bajas', response_model=BajaSalida, status_code=status.HTTP_201_CREATED)
def api_registrar_baja(
    entrada: BajaEntrada,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Da de baja un animal (sin borrarlo) y regresa la baja registrada."""
    try:
        registrar_baja(
            db,
            rancho_id=rancho.rancho_id,
            animal_id=entrada.animal_id,
            tipo=entrada.tipo,
            fecha=entrada.fecha,
            motivo_baja_id=entrada.motivo_baja_id,
            detalle=entrada.detalle,
            precio=entrada.precio,
            comprador=entrada.comprador,
            usuario_id=usuario.usuario_id,
        )
    except ErrorBaja as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return historial_bajas_animal(db, rancho.rancho_id, entrada.animal_id)[0]


@router.get('/api/bajas/mortalidad', response_model=MortalidadSalida)
def api_mortalidad(
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """% de mortalidad al nacimiento del ultimo anio y si esta en alerta (> 3 %)."""
    return mortalidad_al_nacimiento(db, rancho)
