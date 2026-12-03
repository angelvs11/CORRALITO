"""Cartilla sanitaria (SAN-01): vacunas, vitaminas y selenio, desparasitaciones
y tratamientos. API JSON en /api/sanidad/... y pantallas en /sanidad/..."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import usuario_actual
from app.models.animal import Animal
from app.models.evento_sanitario import VIAS_APLICACION
from app.models.usuario import Usuario
from app.schemas.sanidad import AplicacionEntrada
from app.services import sanidad as svc
from app.services.fechas import hoy_mx
from app.services.rancho_actual import (
    exigir_rol,
    obtener_del_rancho,
    ranchos_del_usuario,
    resolver_rancho,
)

router = APIRouter()

ROLES_REGISTRAR = ('productor', 'trabajador', 'tecnico')


# --- API JSON ---


@router.get('/api/sanidad/tipos')
def api_tipos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    """Tipos de aplicacion de la cartilla (vacuna, desparasitacion, vitaminas y selenio...)."""
    svc.sembrar_tipos_evento(db)
    db.commit()
    return [{'tipo_evento_sanitario_id': t.tipo_evento_sanitario_id, 'nombre': t.nombre}
            for t in svc.listar_tipos(db)]


@router.post('/api/sanidad/eventos', status_code=status.HTTP_201_CREATED)
def api_registrar(
    entrada: AplicacionEntrada,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Registra una aplicacion a uno o varios animales del rancho."""
    exigir_rol(usuario, *ROLES_REGISTRAR)
    rancho = resolver_rancho(db, usuario, rancho_id)
    hoy = hoy_mx()
    try:
        eventos = svc.registrar_aplicacion(
            db, rancho.rancho_id, usuario, entrada.animal_ids, entrada.tipo_evento_sanitario_id,
            entrada.fecha, hoy, entrada.producto, entrada.dosis, entrada.via_aplicacion,
            entrada.dias_retiro, entrada.fecha_proxima, entrada.observaciones)
    except svc.ErrorSanidad as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return [svc.evento_a_dict(ev, hoy) for ev in eventos]


@router.get('/api/sanidad/animales/{animal_id}/cartilla')
def api_cartilla(
    animal_id: uuid.UUID,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Cartilla sanitaria de un animal: ultima aplicacion de cada tipo e historial."""
    animal = obtener_del_rancho(db, Animal, animal_id, usuario)
    return svc.cartilla_animal(db, animal, hoy_mx())


@router.get('/api/sanidad/proximas')
def api_proximas(
    rancho_id: uuid.UUID | None = None,
    dias: int = Query(default=svc.DIAS_AVISO, ge=0, le=120),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Refuerzos vencidos o que tocan en los proximos dias."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    return svc.proximas_aplicaciones(db, rancho.rancho_id, hoy_mx(), dias)


@router.get('/api/sanidad/retiro')
def api_retiro(
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Animales en periodo de retiro de un producto (no vender a rastro)."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    return svc.animales_en_retiro(db, rancho.rancho_id, hoy_mx())


# --- Pantallas HTML ---


def _base(db: Session, usuario: Usuario, rancho, **extra) -> dict:
    """Contexto comun de las pantallas de sanidad."""
    return {
        'usuario': usuario,
        'rancho': rancho,
        'ranchos': ranchos_del_usuario(db, usuario),
        'puede_registrar': usuario.rol in ROLES_REGISTRAR,
        **extra,
    }


@router.get('/sanidad')
def pantalla_sanidad(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Inicio de sanidad: proximas aplicaciones, animales en retiro y lista de cartillas."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    svc.sembrar_tipos_evento(db)
    db.commit()
    hoy = hoy_mx()
    return plantillas.TemplateResponse(
        request, 'sanidad/inicio.html',
        _base(db, usuario, rancho,
              proximas=svc.proximas_aplicaciones(db, rancho.rancho_id, hoy),
              retiro=svc.animales_en_retiro(db, rancho.rancho_id, hoy),
              animales=svc.animales_activos(db, rancho.rancho_id),
              registrados=request.query_params.get('registrados')))


def _form_vacio(hoy: date) -> dict:
    """Valores iniciales del formulario de aplicacion."""
    return {'fecha': hoy.isoformat(), 'animal_ids': [], 'tipo': '', 'producto': '', 'dosis': '',
            'via': '', 'dias_retiro': '', 'fecha_proxima': '', 'observaciones': ''}


def _pantalla_registro(request, db, usuario, rancho, form, error=None, codigo=200):
    """Formulario para registrar una aplicacion a uno o varios animales."""
    return plantillas.TemplateResponse(
        request, 'sanidad/registrar.html',
        _base(db, usuario, rancho, tipos=svc.listar_tipos(db), vias=VIAS_APLICACION,
              animales=svc.animales_activos(db, rancho.rancho_id), form=form, error=error),
        status_code=codigo)


@router.get('/sanidad/registrar')
def pantalla_registrar(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    animal_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Formulario de aplicacion; `animal_id` deja preseleccionado un animal."""
    exigir_rol(usuario, *ROLES_REGISTRAR)
    rancho = resolver_rancho(db, usuario, rancho_id)
    svc.sembrar_tipos_evento(db)
    db.commit()
    form = _form_vacio(hoy_mx())
    if animal_id:
        form['animal_ids'] = [str(animal_id)]
    return _pantalla_registro(request, db, usuario, rancho, form)


def _fecha_o_none(texto: str) -> date | None:
    """Fecha ISO de formulario; vacia -> None."""
    return date.fromisoformat(texto) if texto else None


@router.post('/sanidad/registrar')
async def registrar_form(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Guarda la aplicacion capturada en el formulario."""
    exigir_rol(usuario, *ROLES_REGISTRAR)
    rancho = resolver_rancho(db, usuario, rancho_id)
    datos = await request.form()
    form = {
        'fecha': str(datos.get('fecha') or '').strip(),
        'animal_ids': [str(v) for v in datos.getlist('animal_ids')],
        'tipo': str(datos.get('tipo_evento_sanitario_id') or ''),
        'producto': str(datos.get('producto') or ''),
        'dosis': str(datos.get('dosis') or ''),
        'via': str(datos.get('via_aplicacion') or ''),
        'dias_retiro': str(datos.get('dias_retiro') or '').strip(),
        'fecha_proxima': str(datos.get('fecha_proxima') or '').strip(),
        'observaciones': str(datos.get('observaciones') or ''),
    }
    hoy = hoy_mx()
    try:
        if not form['tipo']:
            raise svc.ErrorSanidad('Elige que se aplico.')
        eventos = svc.registrar_aplicacion(
            db, rancho.rancho_id, usuario,
            [uuid.UUID(a) for a in form['animal_ids']], uuid.UUID(form['tipo']),
            _fecha_o_none(form['fecha']) or hoy, hoy,
            form['producto'], form['dosis'], form['via'] or None,
            int(form['dias_retiro']) if form['dias_retiro'] else None,
            _fecha_o_none(form['fecha_proxima']), form['observaciones'])
    except ValueError as exc:  # ErrorSanidad, UUID, fecha o numero mal escritos
        db.rollback()
        mensaje = str(exc) if isinstance(exc, svc.ErrorSanidad) else 'Revisa las fechas y los numeros.'
        return _pantalla_registro(request, db, usuario, rancho, form, error=mensaje, codigo=400)
    return RedirectResponse(
        url=f'/sanidad?rancho_id={rancho.rancho_id}&registrados={len(eventos)}',
        status_code=status.HTTP_303_SEE_OTHER)


@router.get('/sanidad/animales/{animal_id}')
def pantalla_cartilla(
    animal_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Cartilla sanitaria de un animal."""
    animal = obtener_del_rancho(db, Animal, animal_id, usuario)
    rancho = resolver_rancho(db, usuario, animal.rancho_id)
    return plantillas.TemplateResponse(
        request, 'sanidad/cartilla.html',
        _base(db, usuario, rancho, cartilla=svc.cartilla_animal(db, animal, hoy_mx())))
