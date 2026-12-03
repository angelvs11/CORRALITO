"""Rutas HTML ('Mi equipo') y API JSON para cuentas rama y permisos granulares (CORE-05)."""
import uuid
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import (
    requiere_permiso,
    requiere_rancho_activo,
    usuario_actual,
)
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.equipo import (
    CapturaAnimalEntrada,
    TrabajadorCrearEntrada,
    TrabajadorPermisosEntrada,
    TrabajadorSalida,
)
from app.schemas.rancho import AnimalResumenSalida
from app.services.equipo_service import (
    ErrorEquipo,
    PermisoEquipoDenegado,
    TrabajadorNoEncontrado,
    actualizar_permisos_trabajador,
    cambiar_estado_trabajador,
    crear_cuenta_rama,
    editar_animal_en_rancho,
    listar_trabajadores_rancho,
    registrar_animal_en_rancho,
)

router = APIRouter()


async def _leer_datos_formulario(request: Request) -> dict[str, list[str]]:
    """Extrae todos los valores de un formulario HTML urlencoded (incluidos checkboxes)."""
    cuerpo = (await request.body()).decode('utf-8')
    return parse_qs(cuerpo, keep_blank_values=True)


def _primer_valor(datos: dict[str, list[str]], clave: str, defecto: str = '') -> str:
    valores = datos.get(clave)
    return valores[0] if valores else defecto


def _checkbox_activo(datos: dict[str, list[str]], clave: str) -> bool:
    return clave in datos and any(v.lower() in ('1', 'true', 'on', 'si') for v in datos[clave])


def _render_mi_equipo(
    request: Request,
    db: Session,
    usuario: Usuario,
    error: str | None = None,
    mensaje: str | None = None,
    form: dict | None = None,
    status_code: int = status.HTTP_200_OK,
):
    trabajadores = listar_trabajadores_rancho(db, usuario)
    form_default = {
        'nombre': '',
        'correo': '',
        'permiso_ver': True,
        'permiso_capturar': True,
        'permiso_editar': False,
        'permiso_exportar': False,
    }
    if form:
        form_default.update(form)

    return plantillas.TemplateResponse(
        request,
        'equipo/mi_equipo.html',
        {
            'usuario': usuario,
            'seccion_activa': 'mi_equipo',
            'trabajadores': trabajadores,
            'form': form_default,
            'error': error,
            'mensaje': mensaje,
        },
        status_code=status_code,
    )


# --- Pantalla HTML mobile-first: "Mi equipo" ---


@router.get('/equipo/mi-equipo')
def pantalla_mi_equipo(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Muestra la pantalla 'Mi equipo' (solo accesible para el productor dueno del rancho)."""
    try:
        return _render_mi_equipo(request, db, usuario)
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorEquipo as exc:
        return RedirectResponse(url='/ranchos/mi-rancho', status_code=status.HTTP_303_SEE_OTHER)


@router.post('/equipo/mi-equipo')
async def crear_trabajador_web(
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Da de alta una cuenta rama para un trabajador ligada al rancho del dueno."""
    datos = await _leer_datos_formulario(request)
    nombre = _primer_valor(datos, 'nombre')
    correo = _primer_valor(datos, 'correo')
    contrasena = _primer_valor(datos, 'contrasena')
    p_ver = _checkbox_activo(datos, 'permiso_ver')
    p_capturar = _checkbox_activo(datos, 'permiso_capturar')
    p_editar = _checkbox_activo(datos, 'permiso_editar')
    p_exportar = _checkbox_activo(datos, 'permiso_exportar')

    form_actual = {
        'nombre': nombre,
        'correo': correo,
        'permiso_ver': p_ver,
        'permiso_capturar': p_capturar,
        'permiso_editar': p_editar,
        'permiso_exportar': p_exportar,
    }

    try:
        trabajador = crear_cuenta_rama(
            db=db,
            dueno=usuario,
            nombre=nombre,
            correo=correo,
            contrasena=contrasena,
            permiso_ver=p_ver,
            permiso_capturar=p_capturar,
            permiso_editar=p_editar,
            permiso_exportar=p_exportar,
        )
        return _render_mi_equipo(
            request,
            db,
            usuario,
            mensaje=f'Cuenta rama creada para {trabajador.nombre}.',
        )
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorEquipo as exc:
        return _render_mi_equipo(
            request,
            db,
            usuario,
            error=str(exc),
            form=form_actual,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


@router.post('/equipo/mi-equipo/{trabajador_id}/permisos')
async def guardar_permisos_web(
    trabajador_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Actualiza los permisos (ver, capturar, editar, exportar) de un trabajador."""
    datos = await _leer_datos_formulario(request)
    try:
        trabajador = actualizar_permisos_trabajador(
            db=db,
            dueno=usuario,
            trabajador_id=trabajador_id,
            permiso_ver=_checkbox_activo(datos, 'permiso_ver'),
            permiso_capturar=_checkbox_activo(datos, 'permiso_capturar'),
            permiso_editar=_checkbox_activo(datos, 'permiso_editar'),
            permiso_exportar=_checkbox_activo(datos, 'permiso_exportar'),
        )
        return _render_mi_equipo(
            request,
            db,
            usuario,
            mensaje=f'Permisos actualizados para {trabajador.nombre}.',
        )
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post('/equipo/mi-equipo/{trabajador_id}/estado')
async def cambiar_estado_web(
    trabajador_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Desactiva o reactiva una cuenta rama desde 'Mi equipo'."""
    datos = await _leer_datos_formulario(request)
    nuevo_activo = _primer_valor(datos, 'activo', '0') == '1'
    try:
        trabajador = cambiar_estado_trabajador(
            db=db,
            dueno=usuario,
            trabajador_id=trabajador_id,
            activo=nuevo_activo,
        )
        accion = 'reactivada' if trabajador.activo else 'desactivada'
        return _render_mi_equipo(
            request,
            db,
            usuario,
            mensaje=f'Cuenta de {trabajador.nombre} {accion}.',
        )
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# --- Captura operativa en corral (validada por permisos en el servidor) ---


@router.post('/equipo/capturas')
async def captura_rapida_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Permite capturar un animal desde el corral; aparece de inmediato para el dueno."""
    datos = await _leer_datos_formulario(request)
    folio = _primer_valor(datos, 'folio')
    sexo = _primer_valor(datos, 'sexo')
    arete = _primer_valor(datos, 'arete')
    etapa = _primer_valor(datos, 'etapa')

    try:
        registrar_animal_en_rancho(
            db=db,
            rancho_id=rancho.rancho_id,
            folio=folio,
            sexo=sexo,
            arete=arete,
            etapa=etapa,
        )
    except ErrorEquipo as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return RedirectResponse(url='/', status_code=status.HTTP_303_SEE_OTHER)


# --- Endpoints API JSON (/api/equipo) ---


@router.get('/api/equipo', response_model=list[TrabajadorSalida])
def api_listar_equipo(
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Lista las cuentas rama del rancho del productor dueno."""
    try:
        return listar_trabajadores_rancho(db, usuario)
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorEquipo as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post('/api/equipo', response_model=TrabajadorSalida, status_code=status.HTTP_201_CREATED)
def api_crear_trabajador(
    entrada: TrabajadorCrearEntrada,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Da de alta una cuenta rama con sus permisos granulares."""
    try:
        return crear_cuenta_rama(
            db=db,
            dueno=usuario,
            nombre=entrada.nombre,
            correo=entrada.correo,
            contrasena=entrada.contrasena,
            permiso_ver=entrada.permiso_ver,
            permiso_capturar=entrada.permiso_capturar,
            permiso_editar=entrada.permiso_editar,
            permiso_exportar=entrada.permiso_exportar,
        )
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ErrorEquipo as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch('/api/equipo/{trabajador_id}/permisos', response_model=TrabajadorSalida)
def api_actualizar_permisos(
    trabajador_id: uuid.UUID,
    entrada: TrabajadorPermisosEntrada,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Modifica los permisos (ver, capturar, editar, exportar) de un trabajador."""
    try:
        return actualizar_permisos_trabajador(
            db=db,
            dueno=usuario,
            trabajador_id=trabajador_id,
            permiso_ver=entrada.permiso_ver,
            permiso_capturar=entrada.permiso_capturar,
            permiso_editar=entrada.permiso_editar,
            permiso_exportar=entrada.permiso_exportar,
        )
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post('/api/equipo/{trabajador_id}/desactivar', response_model=TrabajadorSalida)
def api_desactivar_trabajador(
    trabajador_id: uuid.UUID,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Desactiva una cuenta rama en el servidor."""
    try:
        return cambiar_estado_trabajador(db, usuario, trabajador_id, activo=False)
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post('/api/equipo/{trabajador_id}/activar', response_model=TrabajadorSalida)
def api_activar_trabajador(
    trabajador_id: uuid.UUID,
    usuario: Usuario = Depends(usuario_actual),
    db: Session = Depends(get_db),
):
    """Reactiva una cuenta rama previamente desactivada."""
    try:
        return cambiar_estado_trabajador(db, usuario, trabajador_id, activo=True)
    except PermisoEquipoDenegado as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post('/api/equipo/capturas', response_model=AnimalResumenSalida, status_code=status.HTTP_201_CREATED)
def api_capturar_animal(
    entrada: CapturaAnimalEntrada,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Captura un animal en el rancho (exige permiso 'capturar'; 403 si no lo tiene)."""
    try:
        return registrar_animal_en_rancho(
            db=db,
            rancho_id=rancho.rancho_id,
            folio=entrada.folio,
            sexo=entrada.sexo,
            arete=entrada.arete,
            etapa=entrada.etapa,
        )
    except ErrorEquipo as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put('/api/equipo/capturas/{animal_id}', response_model=AnimalResumenSalida)
def api_editar_animal(
    animal_id: uuid.UUID,
    entrada: CapturaAnimalEntrada,
    usuario: Usuario = Depends(requiere_permiso('editar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Edita un animal del rancho (exige permiso 'editar'; devuelve 403 si el trabajador no lo tiene)."""
    try:
        return editar_animal_en_rancho(
            db=db,
            rancho_id=rancho.rancho_id,
            animal_id=animal_id,
            folio=entrada.folio,
            sexo=entrada.sexo,
            arete=entrada.arete,
            etapa=entrada.etapa,
        )
    except TrabajadorNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ErrorEquipo as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get('/api/equipo/exportar')
def api_exportar_datos_rancho(
    usuario: Usuario = Depends(requiere_permiso('exportar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
):
    """Verifica permiso 'exportar' antes de descargar informacion del rancho (403 si no lo tiene)."""
    return {'ok': True, 'rancho_id': str(rancho.rancho_id), 'rancho': rancho.nombre}
