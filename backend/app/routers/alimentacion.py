"""Alimentacion: catalogo de ingredientes (ALI-01), formulas por etapa (ALI-02)
y simulador de sustitucion (ALI-03). API JSON en /api/... y pantallas en /alimentacion/..."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import usuario_actual
from app.models.formula import Formula
from app.models.ingrediente import TIPOS_INGREDIENTE
from app.models.usuario import Usuario
from app.schemas.alimentacion import ComposicionEntrada, PrecioEntrada, SimulacionEntrada
from app.services import alimentacion as svc
from app.services.rancho_actual import (
    exigir_rol,
    obtener_del_rancho,
    ranchos_del_usuario,
    resolver_rancho,
)

router = APIRouter()

ROLES_PRECIO = ('productor',)
ROLES_FORMULA = ('productor', 'tecnico')


def _error_400(exc: Exception) -> HTTPException:
    """Convierte un error de validacion del servicio en HTTP 400."""
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _uuid_o_none(valor: str | None) -> uuid.UUID | None:
    """Convierte texto de formulario a UUID; None si viene vacio o mal formado."""
    try:
        return uuid.UUID(valor) if valor else None
    except ValueError:
        return None


# --- API JSON ---


@router.get('/api/ingredientes')
def api_catalogo(
    rancho_id: uuid.UUID | None = None,
    tipo: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Catalogo de granos y forrajes con % de proteina fijo y precio del rancho."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    svc.sembrar_ingredientes(db)
    db.commit()
    return svc.listar_catalogo(db, rancho.rancho_id, tipo)


@router.put('/api/ingredientes/{ingrediente_id}/precio')
def api_fijar_precio(
    ingrediente_id: uuid.UUID,
    entrada: PrecioEntrada,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """El productor captura el precio por kg de un ingrediente para su rancho."""
    exigir_rol(usuario, *ROLES_PRECIO)
    rancho = resolver_rancho(db, usuario, rancho_id)
    try:
        precio = svc.fijar_precio(db, rancho.rancho_id, ingrediente_id, entrada.precio_kg)
    except svc.ErrorAlimentacion as exc:
        raise _error_400(exc) from exc
    return {'ingrediente_id': precio.ingrediente_id, 'precio_kg': float(precio.precio_kg)}


@router.get('/api/formulas')
def api_formulas(
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Formulas de las 5 etapas del rancho (se crean las de referencia si faltan)."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    formulas = svc.asegurar_formulas_base(db, rancho.rancho_id)
    return [svc.resumen_formula(db, f) for f in formulas]


@router.get('/api/formulas/{formula_id}')
def api_formula(
    formula_id: uuid.UUID,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Detalle de una formula con % de proteina y costo por kg."""
    formula = obtener_del_rancho(db, Formula, formula_id, usuario)
    return svc.resumen_formula(db, formula)


@router.put('/api/formulas/{formula_id}/ingredientes')
def api_guardar_composicion(
    formula_id: uuid.UUID,
    entrada: ComposicionEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Reemplaza la composicion de la formula (los % deben sumar 100)."""
    exigir_rol(usuario, *ROLES_FORMULA)
    formula = obtener_del_rancho(db, Formula, formula_id, usuario)
    try:
        svc.guardar_composicion(
            db, formula, [(l.ingrediente_id, l.porcentaje) for l in entrada.ingredientes])
    except svc.ErrorAlimentacion as exc:
        db.rollback()
        raise _error_400(exc) from exc
    return svc.resumen_formula(db, formula)


@router.post('/api/formulas/{formula_id}/simular')
def api_simular(
    formula_id: uuid.UUID,
    entrada: SimulacionEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Simula sustituir un ingrediente; con `guardar=true` aplica el cambio a la formula."""
    formula = obtener_del_rancho(db, Formula, formula_id, usuario)
    try:
        resultado = svc.simular_sustitucion(
            db, formula, entrada.ingrediente_sale_id, entrada.ingrediente_entra_id,
            entrada.porcentaje_sustituido)
        if entrada.guardar:
            exigir_rol(usuario, *ROLES_FORMULA)
            svc.aplicar_simulacion(db, formula, resultado)
    except svc.ErrorAlimentacion as exc:
        db.rollback()
        raise _error_400(exc) from exc
    resultado['guardado'] = entrada.guardar
    return resultado


# --- Pantallas HTML ---


def _contexto(request: Request, db: Session, usuario: Usuario, rancho, **extra) -> dict:
    """Contexto comun de las pantallas de alimentacion."""
    return {
        'usuario': usuario,
        'rancho': rancho,
        'ranchos': ranchos_del_usuario(db, usuario),
        'puede_precio': usuario.rol in ROLES_PRECIO,
        'puede_formula': usuario.rol in ROLES_FORMULA,
        **extra,
    }


@router.get('/alimentacion')
def pantalla_alimentacion(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Menu de alimentacion: catalogo, formulas y simulador."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    formulas = svc.asegurar_formulas_base(db, rancho.rancho_id)
    resumenes = [svc.resumen_formula(db, f) for f in formulas]
    return plantillas.TemplateResponse(
        request, 'alimentacion/inicio.html',
        _contexto(request, db, usuario, rancho, formulas=resumenes))


@router.get('/alimentacion/ingredientes')
def pantalla_catalogo(
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Catalogo de granos y forrajes con precio editable."""
    rancho = resolver_rancho(db, usuario, rancho_id)
    svc.sembrar_ingredientes(db)
    db.commit()
    return plantillas.TemplateResponse(
        request, 'alimentacion/ingredientes.html',
        _contexto(request, db, usuario, rancho, catalogo=svc.listar_catalogo(db, rancho.rancho_id),
                  tipos=TIPOS_INGREDIENTE, error=None, guardado=request.query_params.get('guardado')))


@router.post('/alimentacion/ingredientes/{ingrediente_id}/precio')
async def guardar_precio_form(
    ingrediente_id: uuid.UUID,
    request: Request,
    rancho_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Guarda el precio por kg desde el formulario del catalogo."""
    exigir_rol(usuario, *ROLES_PRECIO)
    rancho = resolver_rancho(db, usuario, rancho_id)
    datos = await request.form()
    try:
        precio = str(datos.get('precio_kg', '')).replace(',', '.').replace('$', '').strip()
        svc.fijar_precio(db, rancho.rancho_id, ingrediente_id, precio)
    except svc.ErrorAlimentacion as exc:
        db.rollback()
        return plantillas.TemplateResponse(
            request, 'alimentacion/ingredientes.html',
            _contexto(request, db, usuario, rancho, catalogo=svc.listar_catalogo(db, rancho.rancho_id),
                      tipos=TIPOS_INGREDIENTE, error=str(exc), guardado=None),
            status_code=status.HTTP_400_BAD_REQUEST)
    return RedirectResponse(
        url=f'/alimentacion/ingredientes?rancho_id={rancho.rancho_id}&guardado={ingrediente_id}',
        status_code=status.HTTP_303_SEE_OTHER)


def _pantalla_formula(request, db, usuario, formula, simulacion=None, error=None, codigo=200):
    """Detalle de formula con el simulador de sustitucion."""
    rancho = formula.rancho_id
    return plantillas.TemplateResponse(
        request, 'alimentacion/formula.html',
        _contexto(request, db, usuario, resolver_rancho(db, usuario, rancho),
                  formula=svc.resumen_formula(db, formula),
                  catalogo=svc.listar_catalogo(db, formula.rancho_id),
                  simulacion=simulacion, error=error,
                  guardado=request.query_params.get('guardado')),
        status_code=codigo)


@router.get('/alimentacion/formulas/{formula_id}')
def pantalla_formula(
    formula_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Pantalla de una formula: ingredientes, proteina, costo y simulador."""
    formula = obtener_del_rancho(db, Formula, formula_id, usuario)
    return _pantalla_formula(request, db, usuario, formula)


@router.post('/alimentacion/formulas/{formula_id}/simular')
async def simular_form(
    formula_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Simula (o guarda, si se pulso 'Guardar cambio') la sustitucion desde el formulario."""
    formula = obtener_del_rancho(db, Formula, formula_id, usuario)
    datos = await request.form()
    sale = _uuid_o_none(datos.get('ingrediente_sale_id'))
    entra = _uuid_o_none(datos.get('ingrediente_entra_id'))
    parte = str(datos.get('porcentaje_sustituido') or '100').replace(',', '.')
    guardar = datos.get('accion') == 'guardar'
    try:
        if sale is None or entra is None:
            raise svc.ErrorAlimentacion('Elige el ingrediente que sale y el que entra.')
        resultado = svc.simular_sustitucion(db, formula, sale, entra, parte)
        if guardar:
            exigir_rol(usuario, *ROLES_FORMULA)
            svc.aplicar_simulacion(db, formula, resultado)
            return RedirectResponse(
                url=f'/alimentacion/formulas/{formula_id}?guardado=1',
                status_code=status.HTTP_303_SEE_OTHER)
    except (svc.ErrorAlimentacion, ArithmeticError, ValueError) as exc:
        db.rollback()
        mensaje = str(exc) if isinstance(exc, svc.ErrorAlimentacion) else 'Revisa los numeros capturados.'
        return _pantalla_formula(request, db, usuario, formula, error=mensaje, codigo=400)
    resultado['form'] = {'sale': str(sale), 'entra': str(entra), 'parte': parte}
    return _pantalla_formula(request, db, usuario, formula, simulacion=resultado)
