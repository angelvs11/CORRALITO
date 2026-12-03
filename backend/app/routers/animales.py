"""Rutas HTML mobile-first y API JSON para inventario, ficha y genealogia (CORE-06..08)."""
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs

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
from app.schemas.animal import (
    AnimalEntrada,
    AnimalFichaSalida,
    ArbolGenealogicoSalida,
    InventarioPaginadoSalida,
)
from app.services.animal_service import (
    POR_PAGINA_DEFECTO,
    AnimalNoEncontrado,
    ErrorAnimal,
    actualizar_animal,
    asegurar_catalogo_razas,
    construir_arbol_genealogico,
    construir_ficha_animal,
    consultar_inventario_paginado,
    crear_animal,
    crear_corral_rancho,
    listar_animales_rancho,
    listar_candidatos_parentesco,
    listar_corrales_rancho,
    listar_estados_inventario_rancho,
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
    categoria: str = 'hembras',
    q: str | None = None,
    lote: str | None = None,
    estado_rep: str | None = None,
    pagina: int = 1,
    por_pagina: int = POR_PAGINA_DEFECTO,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Inventario del rebano con 3 pestanas (Hembras, Sementales, Crias), contadores y paginacion."""
    corral_uuid: uuid.UUID | None = None
    if lote and lote.strip():
        try:
            corral_uuid = uuid.UUID(lote.strip())
        except ValueError:
            corral_uuid = None

    resultado = consultar_inventario_paginado(
        db=db,
        rancho=rancho,
        categoria=categoria,
        busqueda=q,
        corral_id=corral_uuid,
        estado_reproductivo=estado_rep,
        pagina=pagina,
        por_pagina=por_pagina,
    )
    corrales = listar_corrales_rancho(db, rancho.rancho_id)
    estados_disponibles = listar_estados_inventario_rancho(db, rancho.rancho_id)

    return plantillas.TemplateResponse(
        request,
        'animales/lista.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'categoria_activa': resultado['categoria'],
            'contadores': resultado['contadores'],
            'animales': resultado['items'],
            'pagina': resultado['pagina'],
            'por_pagina': resultado['por_pagina'],
            'total': resultado['total'],
            'total_paginas': resultado['total_paginas'],
            'inicio_rango': resultado['inicio_rango'],
            'fin_rango': resultado['fin_rango'],
            'busqueda': q or '',
            'lote_seleccionado': str(corral_uuid) if corral_uuid else '',
            'estado_seleccionado': (estado_rep or '').strip(),
            'corrales': corrales,
            'estados_disponibles': estados_disponibles,
            'puede_capturar': tiene_permiso(usuario, 'capturar'),
        },
    )


@router.post('/animales/lotes')
async def crear_lote_rapido_web(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Crea un corral / lote nuevo en el rancho desde la pantalla de inventario."""
    cuerpo = (await request.body()).decode('utf-8')
    parsed = parse_qs(cuerpo, keep_blank_values=True)
    nombre = (parsed.get('nombre') or [''])[0]
    try:
        crear_corral_rancho(db, rancho.rancho_id, nombre=nombre)
    except ErrorAnimal as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return RedirectResponse(url='/animales', status_code=status.HTTP_303_SEE_OTHER)


@router.get('/animales/nuevo')
def pantalla_nuevo_animal(
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Formulario mobile-first para dar de alta un ovino con su resena completa."""
    razas = asegurar_catalogo_razas(db)
    corrales = listar_corrales_rancho(db, rancho.rancho_id)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id)
    form = {
        'folio': '',
        'arete': '',
        'siniiga': '484',
        'raza_id': '',
        'corral_id': '',
        'sexo': 'hembra',
        'color': '',
        'fecha_nacimiento': '',
        'madre_id': '',
        'padre_id': '',
        'madre_externa': '',
        'padre_externo': '',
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
            'corrales': corrales,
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
    corrales = listar_corrales_rancho(db, rancho.rancho_id)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id)

    form = {
        'folio': str(datos_form.get('folio', '')),
        'arete': str(datos_form.get('arete', '')),
        'siniiga': str(datos_form.get('siniiga', '')),
        'raza_id': str(datos_form.get('raza_id', '')),
        'corral_id': str(datos_form.get('corral_id', '')),
        'sexo': str(datos_form.get('sexo', 'hembra')),
        'color': str(datos_form.get('color', '')),
        'fecha_nacimiento': str(datos_form.get('fecha_nacimiento', '')),
        'madre_id': str(datos_form.get('madre_id', '')),
        'padre_id': str(datos_form.get('padre_id', '')),
        'madre_externa': str(datos_form.get('madre_externa', '')),
        'padre_externo': str(datos_form.get('padre_externo', '')),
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

        siniiga_val = None if form['siniiga'].strip() == '484' else form['siniiga']

        animal = crear_animal(
            db=db,
            rancho_id=rancho.rancho_id,
            folio=form['folio'],
            arete=form['arete'],
            siniiga=siniiga_val,
            raza_id=_parsear_uuid_opcional(form['raza_id'], 'raza'),
            corral_id=_parsear_uuid_opcional(form['corral_id'], 'lote o corral'),
            sexo=form['sexo'],
            color=form['color'],
            fecha_nacimiento=_parsear_fecha_opcional(form['fecha_nacimiento']),
            madre_id=_parsear_uuid_opcional(form['madre_id'], 'madre'),
            padre_id=_parsear_uuid_opcional(form['padre_id'], 'padre'),
            madre_externa=form['madre_externa'],
            padre_externo=form['padre_externo'],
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
                'corrales': corrales,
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
    """Muestra la ficha individual ('acta de nacimiento') con enlaces bidireccionales a madre, padre y crias."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    ficha = construir_ficha_animal(animal, db=db)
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


@router.get('/animales/{animal_id}/genealogia')
def ver_genealogia_animal_web(
    animal_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Muestra el arbol genealogico de 3 generaciones (certificado de registro) y crias."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    arbol = construir_arbol_genealogico(db, animal)
    return plantillas.TemplateResponse(
        request,
        'animales/genealogia.html',
        {
            'usuario': usuario,
            'seccion_activa': 'inventario',
            'rancho_activo': rancho,
            'arbol': arbol,
            'ficha': arbol['ejemplar'],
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
    corrales = listar_corrales_rancho(db, rancho.rancho_id)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id, excluir_animal_id=animal.animal_id)

    form = {
        'folio': animal.folio,
        'arete': animal.arete or '',
        'siniiga': animal.siniiga or '',
        'raza_id': str(animal.raza_id) if animal.raza_id else '',
        'corral_id': str(animal.corral_id) if animal.corral_id else '',
        'sexo': animal.sexo,
        'color': animal.color or '',
        'fecha_nacimiento': animal.fecha_nacimiento.isoformat() if animal.fecha_nacimiento else '',
        'madre_id': str(animal.madre_id) if animal.madre_id else '',
        'padre_id': str(animal.padre_id) if animal.padre_id else '',
        'madre_externa': animal.madre_externa or '',
        'padre_externo': animal.padre_externo or '',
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
            'corrales': corrales,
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
    corrales = listar_corrales_rancho(db, rancho.rancho_id)
    madres, padres = listar_candidatos_parentesco(db, rancho.rancho_id, excluir_animal_id=animal.animal_id)

    form = {
        'folio': str(datos_form.get('folio', '')),
        'arete': str(datos_form.get('arete', '')),
        'siniiga': str(datos_form.get('siniiga', '')),
        'raza_id': str(datos_form.get('raza_id', '')),
        'corral_id': str(datos_form.get('corral_id', '')),
        'sexo': str(datos_form.get('sexo', animal.sexo)),
        'color': str(datos_form.get('color', '')),
        'fecha_nacimiento': str(datos_form.get('fecha_nacimiento', '')),
        'madre_id': str(datos_form.get('madre_id', '')),
        'padre_id': str(datos_form.get('padre_id', '')),
        'madre_externa': str(datos_form.get('madre_externa', '')),
        'padre_externo': str(datos_form.get('padre_externo', '')),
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
            corral_id=_parsear_uuid_opcional(form['corral_id'], 'lote o corral'),
            sexo=form['sexo'],
            color=form['color'],
            fecha_nacimiento=_parsear_fecha_opcional(form['fecha_nacimiento']),
            madre_id=_parsear_uuid_opcional(form['madre_id'], 'madre'),
            padre_id=_parsear_uuid_opcional(form['padre_id'], 'padre'),
            madre_externa=form['madre_externa'],
            padre_externo=form['padre_externo'],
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
                'corrales': corrales,
                'madres': madres,
                'padres': padres,
                'motivos_ingreso': MOTIVOS_INGRESO,
                'form': form,
                'error': str(exc),
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )


# --- Endpoints API JSON (/api/animales e /api/inventario) ---


@router.get('/api/inventario', response_model=InventarioPaginadoSalida)
def api_inventario_paginado(
    categoria: str = 'hembras',
    q: str | None = None,
    lote: uuid.UUID | None = None,
    estado_rep: str | None = None,
    pagina: int = 1,
    por_pagina: int = POR_PAGINA_DEFECTO,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Devuelve el inventario paginado con contadores por categoria (Hembras, Sementales, Crias)."""
    return consultar_inventario_paginado(
        db=db,
        rancho=rancho,
        categoria=categoria,
        busqueda=q,
        corral_id=lote,
        estado_reproductivo=estado_rep,
        pagina=pagina,
        por_pagina=por_pagina,
    )


@router.get('/api/animales', response_model=list[AnimalFichaSalida])
def api_listar_animales(
    sexo: str | None = None,
    q: str | None = None,
    lote: uuid.UUID | None = None,
    estado_rep: str | None = None,
    incluir_bajas: bool = False,
    pagina: int | None = None,
    por_pagina: int = POR_PAGINA_DEFECTO,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Lista los animales del rancho activo en formato JSON."""
    limite = por_pagina if pagina is not None else None
    offset = ((max(1, pagina) - 1) * por_pagina) if pagina is not None else 0
    animales = listar_animales_rancho(
        db,
        rancho.rancho_id,
        sexo=sexo,
        busqueda=q,
        corral_id=lote,
        estado_reproductivo=estado_rep,
        incluir_bajas=incluir_bajas,
        limite=limite,
        offset=offset,
    )
    return [construir_ficha_animal(a, db=db) for a in animales]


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
            corral_id=entrada.corral_id,
            sexo=entrada.sexo,
            color=entrada.color,
            fecha_nacimiento=entrada.fecha_nacimiento,
            madre_id=entrada.madre_id,
            padre_id=entrada.padre_id,
            madre_externa=entrada.madre_externa,
            padre_externo=entrada.padre_externo,
            etapa=entrada.etapa,
            estado_reproductivo=entrada.estado_reproductivo,
            motivo_ingreso=entrada.motivo_ingreso,
            criador=entrada.criador,
            propietario=entrada.propietario,
            foto_url=entrada.foto_url,
            campeonatos=entrada.campeonatos,
        )
        return construir_ficha_animal(animal, db=db)
    except ErrorAnimal as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get('/api/animales/{animal_id}', response_model=AnimalFichaSalida)
def api_obtener_ficha_animal(
    animal_id: uuid.UUID,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Devuelve la ficha individual ('acta de nacimiento') con padres y crias."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return construir_ficha_animal(animal, db=db)


@router.get('/api/animales/{animal_id}/genealogia', response_model=ArbolGenealogicoSalida)
def api_obtener_genealogia_animal(
    animal_id: uuid.UUID,
    usuario: Usuario = Depends(requiere_permiso('ver')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Devuelve el arbol genealogico de 3 generaciones (padres, abuelos, bisabuelos) y crias."""
    try:
        animal = obtener_animal_del_rancho(db, rancho.rancho_id, animal_id)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return construir_arbol_genealogico(db, animal)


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
            corral_id=entrada.corral_id,
            sexo=entrada.sexo,
            color=entrada.color,
            fecha_nacimiento=entrada.fecha_nacimiento,
            madre_id=entrada.madre_id,
            padre_id=entrada.padre_id,
            madre_externa=entrada.madre_externa,
            padre_externo=entrada.padre_externo,
            etapa=entrada.etapa,
            estado_reproductivo=entrada.estado_reproductivo,
            motivo_ingreso=entrada.motivo_ingreso,
            criador=entrada.criador,
            propietario=entrada.propietario,
            foto_url=entrada.foto_url,
            campeonatos=entrada.campeonatos,
        )
        return construir_ficha_animal(animal, db=db)
    except AnimalNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ErrorAnimal as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


