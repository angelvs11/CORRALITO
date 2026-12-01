"""Rutas HTML mobile-first y API JSON para ficha individual e inventario de animales (CORE-06)."""
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.core.db import get_db
from app.core.plantillas import plantillas
from app.core.security import (
    requiere_permiso,
    requiere_rancho_activo,
    tiene_permiso,
)
from app.models.animal import MOTIVOS_INGRESO
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.animal import AnimalEntrada, AnimalFichaSalida
from app.services.animal_service import (
    AnimalNoEncontrado,
    ErrorAnimal,
    actualizar_animal,
    asegurar_catalogo_razas,
    construir_ficha_animal,
    crear_animal,
    listar_animales_rancho,
    listar_candidatos_parentesco,
    obtener_animal_del_rancho,
)
from app.services.bajas_service import ETIQUETAS_TIPO, crias_de_madre, historial_bajas_animal

router = APIRouter()

DIR_FOTOS_ANIMALES = Path(__file__).resolve().parents[1] / 'static' / 'uploads' / 'animales'
EXTENSIONES_PERMITIDAS = {'.jpg', '.jpeg', '.png', '.webp'}


def _parsear_uuid_opcional(valor: str | None, nombre_campo: str) -> uuid.UUID | None:
    limpio = (valor or '').strip()
    if not limpio:
        return None
    try:
        return uuid.UUID(limpio)
    except ValueError as exc:
        raise ErrorAnimal(f'El valor seleccionado en {nombre_campo} no es valido.') from exc


def _parsear_fecha_opcional(valor: str | None) -> date | None:
    limpio = (valor or '').strip()
    if not limpio:
        return None
    try:
        return date.fromisoformat(limpio)
    except ValueError as exc:
        raise ErrorAnimal('La fecha de nacimiento debe tener formato YYYY-MM-DD.') from exc


async def _guardar_foto_subida(archivo: UploadFile | None) -> str | None:
    """Guarda localmente la foto subida del animal y devuelve su URL en /static/uploads/animales/."""
    if archivo is None or not getattr(archivo, 'filename', ''):
        return None
    nombre_orig = Path(archivo.filename).name
    ext = Path(nombre_orig).suffix.lower()
    if ext not in EXTENSIONES_PERMITIDAS:
        raise ErrorAnimal('Formato de foto no soportado. Usa JPG, PNG o WEBP.')
    contenido = await archivo.read()
    if not contenido:
        return None
    DIR_FOTOS_ANIMALES.mkdir(parents=True, exist_ok=True)
    nombre_destino = f'{uuid.uuid4().hex}{ext}'
    (DIR_FOTOS_ANIMALES / nombre_destino).write_bytes(contenido)
    return f'/static/uploads/animales/{nombre_destino}'


# --- Pantallas HTML mobile-first ---


@router.get('/animales')
def lista_animales_web(
    request: Request,
    sexo: str | None = None,
    q: str | None = None,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Lista mobile-first de animales del rancho activo con filtro por sexo y busqueda."""
    animales = listar_animales_rancho(db, rancho.rancho_id, sexo=sexo, busqueda=q)
    fichas = [construir_ficha_animal(a) for a in animales]
    return plantillas.TemplateResponse(
        request,
        'animales/lista.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'animales': fichas,
            'filtro_sexo': (sexo or '').strip().lower(),
            'busqueda': q or '',
            'puede_capturar': tiene_permiso(usuario, 'capturar'),
        },
    )


@router.get('/animales/nuevo')
def pantalla_nuevo_animal(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Formulario mobile-first para dar de alta un ovino con su resena completa."""
    razas = asegurar_catalogo_razas(db)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id)
    form = {
        'folio': '',
        'arete': '',
        'siniiga': '484',
        'raza_id': '',
        'sexo': 'hembra',
        'color': '',
        'fecha_nacimiento': '',
        'madre_id': '',
        'padre_id': '',
        'etapa': '',
        'estado_reproductivo': '',
        'motivo_ingreso': 'nacimiento',
        'criador': rancho.nombre,
        'propietario': rancho.propietario or usuario.nombre,
        'foto_url': '',
        'campeonatos': '',
    }
    return plantillas.TemplateResponse(
        request,
        'animales/formulario.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'animal': None,
            'razas': razas,
            'madres': madres,
            'padres': padres,
            'motivos_ingreso': MOTIVOS_INGRESO,
            'form': form,
            'error': None,
        },
    )


@router.post('/animales/nuevo')
async def guardar_nuevo_animal_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Procesa el alta del animal en celular y redirige a su ficha individual."""
    datos_form = await request.form()
    razas = asegurar_catalogo_razas(db)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id)

    form = {
        'folio': str(datos_form.get('folio', '')),
        'arete': str(datos_form.get('arete', '')),
        'siniiga': str(datos_form.get('siniiga', '')),
        'raza_id': str(datos_form.get('raza_id', '')),
        'sexo': str(datos_form.get('sexo', 'hembra')),
        'color': str(datos_form.get('color', '')),
        'fecha_nacimiento': str(datos_form.get('fecha_nacimiento', '')),
        'madre_id': str(datos_form.get('madre_id', '')),
        'padre_id': str(datos_form.get('padre_id', '')),
        'etapa': str(datos_form.get('etapa', '')),
        'estado_reproductivo': str(datos_form.get('estado_reproductivo', '')),
        'motivo_ingreso': str(datos_form.get('motivo_ingreso', '')),
        'criador': str(datos_form.get('criador', '')),
        'propietario': str(datos_form.get('propietario', '')),
        'foto_url': str(datos_form.get('foto_url', '')),
        'campeonatos': str(datos_form.get('campeonatos', '')),
    }

    try:
        archivo_foto = datos_form.get('foto')
        url_subida = await _guardar_foto_subida(archivo_foto if isinstance(archivo_foto, UploadFile) else None)
        foto_final = url_subida or form['foto_url'] or None

        # Si el usuario dejo solo el prefijo sugerido '484' sin digitos extra, tratar como vacio
        siniiga_val = None if form['siniiga'].strip() == '484' else form['siniiga']

        animal = crear_animal(
            db=db,
            rancho_id=rancho.rancho_id,
            folio=form['folio'],
            arete=form['arete'],
            siniiga=siniiga_val,
            raza_id=_parsear_uuid_opcional(form['raza_id'], 'raza'),
            sexo=form['sexo'],
            color=form['color'],
            fecha_nacimiento=_parsear_fecha_opcional(form['fecha_nacimiento']),
            madre_id=_parsear_uuid_opcional(form['madre_id'], 'madre'),
            padre_id=_parsear_uuid_opcional(form['padre_id'], 'padre'),
            etapa=form['etapa'],
            estado_reproductivo=form['estado_reproductivo'],
            motivo_ingreso=form['motivo_ingreso'],
            criador=form['criador'],
            propietario=form['propietario'],
            foto_url=foto_final,
            campeonatos=form['campeonatos'],
        )
        return RedirectResponse(
            url=f'/animales/{animal.animal_id}',
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ErrorAnimal as exc:
        return plantillas.TemplateResponse(
            request,
            'animales/formulario.html',
            {
                'usuario': usuario,
                'seccion_activa': 'inventario',
                'rancho_activo': rancho,
                'animal': None,
                'razas': razas,
                'madres': madres,
                'padres': padres,
                'motivos_ingreso': MOTIVOS_INGRESO,
                'form': form,
                'error': str(exc),
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )


@router.get('/animales/{animal_id}')
def ver_ficha_animal_web(
    animal_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Muestra la ficha individual ('acta de nacimiento') con encabezado rosa/azul segun sexo."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    ficha = construir_ficha_animal(animal)
    crias = None
    if animal.sexo == 'hembra':
        crias = crias_de_madre(db, rancho.rancho_id, animal.animal_id, rancho.dias_destete or 75)
    return plantillas.TemplateResponse(
        request,
        'animales/ficha.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'ficha': ficha,
            'puede_editar': tiene_permiso(usuario, 'editar'),
            # IND-03: historial de bajas y crias (incluye las dadas de baja) para evaluar a la madre
            'puede_capturar': tiene_permiso(usuario, 'capturar'),
            'historial_bajas': historial_bajas_animal(db, rancho.rancho_id, animal.animal_id),
            'crias': crias,
            'etiquetas_tipo': ETIQUETAS_TIPO,
        },
    )


@router.get('/animales/{animal_id}/editar')
def pantalla_editar_animal(
    animal_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('editar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Muestra el formulario mobile-first para editar la ficha individual del animal."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    razas = asegurar_catalogo_razas(db)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id, excluir_animal_id=animal.animal_id)

    form = {
        'folio': animal.folio,
        'arete': animal.arete or '',
        'siniiga': animal.siniiga or '',
        'raza_id': str(animal.raza_id) if animal.raza_id else '',
        'sexo': animal.sexo,
        'color': animal.color or '',
        'fecha_nacimiento': animal.fecha_nacimiento.isoformat() if animal.fecha_nacimiento else '',
        'madre_id': str(animal.madre_id) if animal.madre_id else '',
        'padre_id': str(animal.padre_id) if animal.padre_id else '',
        'etapa': animal.etapa or '',
        'estado_reproductivo': animal.estado_reproductivo or '',
        'motivo_ingreso': animal.motivo_ingreso or '',
        'criador': animal.criador or '',
        'propietario': animal.propietario or '',
        'foto_url': animal.foto_url or '',
        'campeonatos': animal.campeonatos or '',
    }

    return plantillas.TemplateResponse(
        request,
        'animales/formulario.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'animal': animal,
            'razas': razas,
            'madres': madres,
            'padres': padres,
            'motivos_ingreso': MOTIVOS_INGRESO,
            'form': form,
            'error': None,
        },
    )


@router.post('/animales/{animal_id}/editar')
async def guardar_edicion_animal_web(
    animal_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('editar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Guarda los cambios de la ficha del animal y redirige a su vista."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    datos_form = await request.form()
    razas = asegurar_catalogo_razas(db)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id, excluir_animal_id=animal.animal_id)

    form = {
        'folio': str(datos_form.get('folio', '')),
        'arete': str(datos_form.get('arete', '')),
        'siniiga': str(datos_form.get('siniiga', '')),
        'raza_id': str(datos_form.get('raza_id', '')),
        'sexo': str(datos_form.get('sexo', animal.sexo)),
        'color': str(datos_form.get('color', '')),
        'fecha_nacimiento': str(datos_form.get('fecha_nacimiento', '')),
        'madre_id': str(datos_form.get('madre_id', '')),
        'padre_id': str(datos_form.get('padre_id', '')),
        'etapa': str(datos_form.get('etapa', '')),
        'estado_reproductivo': str(datos_form.get('estado_reproductivo', '')),
        'motivo_ingreso': str(datos_form.get('motivo_ingreso', '')),
        'criador': str(datos_form.get('criador', '')),
        'propietario': str(datos_form.get('propietario', '')),
        'foto_url': str(datos_form.get('foto_url', '')),
        'campeonatos': str(datos_form.get('campeonatos', '')),
    }

    try:
        archivo_foto = datos_form.get('foto')
        url_subida = await _guardar_foto_subida(archivo_foto if isinstance(archivo_foto, UploadFile) else None)
        foto_final = url_subida or form['foto_url'] or animal.foto_url

        actualizar_animal(
            db=db,
            rancho_id=rancho.rancho_id,
            animal_id=animal.animal_id,
            folio=form['folio'],
            arete=form['arete'],
            siniiga=form['siniiga'],
            raza_id=_parsear_uuid_opcional(form['raza_id'], 'raza'),
            sexo=form['sexo'],
            color=form['color'],
            fecha_nacimiento=_parsear_fecha_opcional(form['fecha_nacimiento']),
            madre_id=_parsear_uuid_opcional(form['madre_id'], 'madre'),
            padre_id=_parsear_uuid_opcional(form['padre_id'], 'padre'),
            etapa=form['etapa'],
            estado_reproductivo=form['estado_reproductivo'],
            motivo_ingreso=form['motivo_ingreso'],
            criador=form['criador'],
            propietario=form['propietario'],
            foto_url=foto_final,
            campeonatos=form['campeonatos'],
        )
        return RedirectResponse(
            url=f'/animales/{animal.animal_id}',
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ErrorAnimal as exc:
        return plantillas.TemplateResponse(
            request,
            'animales/formulario.html',
            {
                'usuario': usuario,
                'seccion_activa': 'inventario',
                'rancho_activo': rancho,
                'animal': animal,
                'razas': razas,
                'madres': madres,
                'padres': padres,
                'motivos_ingreso': MOTIVOS_INGRESO,
                'form': form,
                'error': str(exc),
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )


# --- Endpoints API JSON (/api/animales) ---


@router.get('/api/animales', response_model=list[AnimalFichaSalida])
def api_listar_animales(
    sexo: str | None = None,
    q: str | None = None,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Lista los animales del rancho activo en formato JSON."""
    animales = listar_animales_rancho(db, rancho.rancho_id, sexo=sexo, busqueda=q)
    return [construir_ficha_animal(a) for a in animales]


@router.post('/api/animales', response_model=AnimalFichaSalida, status_code=status.HTTP_201_CREATED)
def api_crear_animal(
    entrada: AnimalEntrada,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Crea un animal nuevo en el rancho activo y devuelve su ficha calculada."""
    try:
        animal = crear_animal(
            db=db,
            rancho_id=rancho.rancho_id,
            folio=entrada.folio,
            arete=entrada.arete,
            siniiga=entrada.siniiga,
            raza_id=entrada.raza_id,
            sexo=entrada.sexo,
            color=entrada.color,
            fecha_nacimiento=entrada.fecha_nacimiento,
            madre_id=entrada.madre_id,
            padre_id=entrada.padre_id,
            etapa=entrada.etapa,
            estado_reproductivo=entrada.estado_reproductivo,
            motivo_ingreso=entrada.motivo_ingreso,
            criador=entrada.criador,
            propietario=entrada.propietario,
            foto_url=entrada.foto_url,
            campeonatos=entrada.campeonatos,
        )
        return construir_ficha_animal(animal)
    except ErrorAnimal as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get('/api/animales/{animal_id}', response_model=AnimalFichaSalida)
def api_obtener_ficha_animal(
    animal_id: uuid.UUID,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Devuelve la ficha individual ('acta de nacimiento') de un animal del rancho."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return construir_ficha_animal(animal)


@router.put('/api/animales/{animal_id}', response_model=AnimalFichaSalida)
def api_actualizar_animal(
    animal_id: uuid.UUID,
    entrada: AnimalEntrada,
    usuario: Usuario = Depends(requiere_permiso('editar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Actualiza los datos de la ficha individual de un animal (exige permiso 'editar')."""
    try:
        animal = actualizar_animal(
            db=db,
            rancho_id=rancho.rancho_id,
            animal_id=animal_id,
            folio=entrada.folio,
            arete=entrada.arete,
            siniiga=entrada.siniiga,
            raza_id=entrada.raza_id,
            sexo=entrada.sexo,
            color=entrada.color,
            fecha_nacimiento=entrada.fecha_nacimiento,
            madre_id=entrada.madre_id,
            padre_id=entrada.padre_id,
            etapa=entrada.etapa,
            estado_reproductivo=entrada.estado_reproductivo,
            motivo_ingreso=entrada.motivo_ingreso,
            criador=entrada.criador,
            propietario=entrada.propietario,
            foto_url=entrada.foto_url,
            campeonatos=entrada.campeonatos,
        )
        return construir_ficha_animal(animal)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ErrorAnimal as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
