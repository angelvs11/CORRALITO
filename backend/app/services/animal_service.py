"""Logica de negocio para ficha individual e inventario del rebano (CORE-06 / CORE-07)."""
import calendar
import math
import uuid
from datetime import date, timedelta

from sqlalchemy import and_, case, func, not_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.animal import (
    MOTIVOS_INGRESO,
    RAZAS_INICIALES,
    SEXOS,
    Animal,
)
from app.models.corral import Corral
from app.models.rancho import Rancho
from app.models.raza import Raza

CATEGORIAS_INVENTARIO = ('hembras', 'sementales', 'crias')
ETAPAS_CRIA = ('cria', 'cría', 'lactante')
ETAPAS_NO_CRIA = ('adulta', 'adulto', 'semental', 'borrega', 'borrego', 'vientre', 'destete')
POR_PAGINA_DEFECTO = 50
POR_PAGINA_MAXIMO = 200


class ErrorAnimal(ValueError):
    """Error de validacion en los datos de la ficha del animal o lote."""


class AnimalNoEncontrado(LookupError):
    """El animal no existe o pertenece a otro rancho."""


def _uuid_raza_determinista(nombre: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/razas/{nombre}')


def asegurar_catalogo_razas(db: Session) -> list[Raza]:
    """Garantiza que las razas ovinas estandar existan en el catalogo y las devuelve ordenadas."""
    existentes = {r.nombre for r in db.query(Raza).all()}
    faltantes = [nombre for nombre in RAZAS_INICIALES if nombre not in existentes]
    if faltantes:
        for nombre in faltantes:
            db.add(Raza(raza_id=_uuid_raza_determinista(nombre), nombre=nombre))
        db.commit()

    orden_preferido = {nombre: idx for idx, nombre in enumerate(RAZAS_INICIALES)}
    razas = db.query(Raza).all()
    razas.sort(key=lambda r: (orden_preferido.get(r.nombre, 999), r.nombre))
    return razas


def listar_corrales_rancho(db: Session, rancho_id: uuid.UUID) -> list[Corral]:
    """Devuelve los corrales / lotes del rancho ordenados por nombre."""
    return (
        db.query(Corral)
        .filter(Corral.rancho_id == rancho_id)
        .order_by(Corral.nombre.asc())
        .all()
    )


def crear_corral_rancho(
    db: Session,
    rancho_id: uuid.UUID,
    nombre: str,
    descripcion: str | None = None,
) -> Corral:
    """Crea un corral o lote en el rancho para organizar el inventario."""
    nombre_limpio = (nombre or '').strip()
    if len(nombre_limpio) < 2:
        raise ErrorAnimal('El nombre del lote o corral debe tener al menos 2 caracteres.')

    existente = db.query(Corral).filter(
        Corral.rancho_id == rancho_id,
        func.lower(Corral.nombre) == nombre_limpio.lower(),
    ).first()
    if existente is not None:
        raise ErrorAnimal(f'Ya existe un lote llamado "{nombre_limpio}" en este rancho.')

    corral = Corral(
        rancho_id=rancho_id,
        nombre=nombre_limpio,
        descripcion=(descripcion or '').strip() or None,
    )
    db.add(corral)
    db.commit()
    db.refresh(corral)
    return corral


def calcular_edad_meses_dias(
    fecha_nacimiento: date | None,
    referencia: date | None = None,
) -> tuple[int | None, int | None, str]:
    """Calcula la edad exacta en (meses, dias, texto_legible) a partir de fecha_nacimiento."""
    if fecha_nacimiento is None:
        return None, None, 'Sin fecha de nacimiento'

    hoy = referencia or date.today()
    if fecha_nacimiento > hoy:
        return 0, 0, '0 meses y 0 dias'

    meses = (hoy.year - fecha_nacimiento.year) * 12 + (hoy.month - fecha_nacimiento.month)
    if hoy.day < fecha_nacimiento.day:
        meses -= 1
        mes_anterior = 12 if hoy.month == 1 else hoy.month - 1
        anio_anterior = hoy.year - 1 if hoy.month == 1 else hoy.year
        dias_mes_anterior = calendar.monthrange(anio_anterior, mes_anterior)[1]
        dia_ancla = min(fecha_nacimiento.day, dias_mes_anterior)
        dias = (dias_mes_anterior - dia_ancla) + hoy.day
    else:
        dias = hoy.day - fecha_nacimiento.day

    etiqueta_mes = 'mes' if meses == 1 else 'meses'
    etiqueta_dia = 'dia' if dias == 1 else 'dias'
    return meses, dias, f'{meses} {etiqueta_mes} y {dias} {etiqueta_dia}'


def clasificar_categoria_animal(
    animal: Animal,
    dias_destete: int = 75,
    referencia: date | None = None,
) -> str:
    """Clasifica un ovino activo en 'hembras', 'sementales' o 'crias'."""
    hoy = referencia or date.today()
    etapa_norm = (animal.etapa or '').strip().lower()

    es_cria = False
    if etapa_norm in ETAPAS_CRIA:
        es_cria = True
    elif (
        etapa_norm not in ETAPAS_NO_CRIA
        and animal.fecha_nacimiento is not None
        and animal.fecha_nacimiento >= (hoy - timedelta(days=dias_destete))
    ):
        es_cria = True

    if es_cria:
        return 'crias'
    if animal.sexo == 'hembra':
        return 'hembras'
    return 'sementales'


def _expresion_es_cria(dias_destete: int = 75, referencia: date | None = None):
    """Expresion SQL equivalente a clasificar_categoria_animal == 'crias'."""
    hoy = referencia or date.today()
    fecha_limite = hoy - timedelta(days=dias_destete)
    etapa_lower = func.lower(func.coalesce(Animal.etapa, ''))
    return or_(
        etapa_lower.in_(ETAPAS_CRIA),
        and_(
            not_(etapa_lower.in_(ETAPAS_NO_CRIA)),
            Animal.fecha_nacimiento.is_not(None),
            Animal.fecha_nacimiento >= fecha_limite,
        ),
    )


def _normalizar_siniiga(siniiga: str | None) -> str | None:
    limpio = (siniiga or '').strip().upper()
    if not limpio:
        return None
    if not limpio.startswith('484'):
        raise ErrorAnimal('El chip SINIIGA debe iniciar con el prefijo 484 (ej. 484000012345).')
    if len(limpio) < 6:
        raise ErrorAnimal('El identificador SINIIGA es demasiado corto; incluye el prefijo 484 y los digitos del arete.')
    return limpio


def _validar_parentesco(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id_actual: uuid.UUID | None,
    madre_id: uuid.UUID | None,
    padre_id: uuid.UUID | None,
) -> None:
    """Valida que madre sea hembra del mismo rancho y padre sea macho del mismo rancho."""
    if madre_id is not None:
        if animal_id_actual is not None and madre_id == animal_id_actual:
            raise ErrorAnimal('Un animal no puede ser su propia madre.')
        madre = db.query(Animal).filter(
            Animal.animal_id == madre_id,
            Animal.rancho_id == rancho_id,
        ).first()
        if madre is None:
            raise ErrorAnimal('La madre seleccionada no pertenece a este rancho.')
        if madre.sexo != 'hembra':
            raise ErrorAnimal('La madre seleccionada debe ser hembra.')

    if padre_id is not None:
        if animal_id_actual is not None and padre_id == animal_id_actual:
            raise ErrorAnimal('Un animal no puede ser su propio padre.')
        padre = db.query(Animal).filter(
            Animal.animal_id == padre_id,
            Animal.rancho_id == rancho_id,
        ).first()
        if padre is None:
            raise ErrorAnimal('El padre seleccionado no pertenece a este rancho.')
        if padre.sexo != 'macho':
            raise ErrorAnimal('El padre seleccionado debe ser macho.')


def _validar_y_preparar_datos(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id_actual: uuid.UUID | None,
    folio: str,
    sexo: str,
    arete: str | None = None,
    siniiga: str | None = None,
    raza_id: uuid.UUID | None = None,
    corral_id: uuid.UUID | None = None,
    color: str | None = None,
    fecha_nacimiento: date | None = None,
    madre_id: uuid.UUID | None = None,
    padre_id: uuid.UUID | None = None,
    etapa: str | None = None,
    estado_reproductivo: str | None = None,
    motivo_ingreso: str | None = None,
    criador: str | None = None,
    propietario: str | None = None,
    foto_url: str | None = None,
    campeonatos: str | None = None,
) -> dict:
    """Valida reglas de negocio de la ficha individual antes de guardar."""
    folio_limpio = (folio or '').strip()
    if not folio_limpio:
        raise ErrorAnimal('El folio del animal es obligatorio.')

    sexo_limpio = (sexo or '').strip().lower()
    if sexo_limpio not in SEXOS:
        raise ErrorAnimal('El sexo debe ser hembra o macho.')

    arete_limpio = (arete or '').strip() or None
    siniiga_limpio = _normalizar_siniiga(siniiga)

    if fecha_nacimiento is not None and fecha_nacimiento > date.today():
        raise ErrorAnimal('La fecha de nacimiento no puede ser futura.')

    motivo_limpio = (motivo_ingreso or '').strip().lower() or None
    if motivo_limpio is not None and motivo_limpio not in MOTIVOS_INGRESO:
        raise ErrorAnimal(
            f"Motivo de ingreso invalido. Usa uno de: {', '.join(MOTIVOS_INGRESO)}."
        )

    if raza_id is not None:
        raza = db.query(Raza).filter(Raza.raza_id == raza_id).first()
        if raza is None:
            raise ErrorAnimal('La raza seleccionada no existe en el catalogo.')

    if corral_id is not None:
        corral = db.query(Corral).filter(
            Corral.corral_id == corral_id,
            Corral.rancho_id == rancho_id,
        ).first()
        if corral is None:
            raise ErrorAnimal('El lote o corral seleccionado no pertenece a este rancho.')

    # Validar folio unico dentro del mismo rancho (dos ranchos distintos SI pueden repetir folio)
    q_folio = db.query(Animal).filter(
        Animal.rancho_id == rancho_id,
        Animal.folio == folio_limpio,
    )
    if animal_id_actual is not None:
        q_folio = q_folio.filter(Animal.animal_id != animal_id_actual)
    if q_folio.first() is not None:
        raise ErrorAnimal(f'Ya existe un animal con el folio {folio_limpio} en este rancho.')

    # Validar arete unico dentro del mismo rancho
    if arete_limpio is not None:
        q_arete = db.query(Animal).filter(
            Animal.rancho_id == rancho_id,
            Animal.arete == arete_limpio,
        )
        if animal_id_actual is not None:
            q_arete = q_arete.filter(Animal.animal_id != animal_id_actual)
        if q_arete.first() is not None:
            raise ErrorAnimal(f'Ya existe un animal con el arete {arete_limpio} en este rancho.')

    # Validar SINIIGA unico globalmente en todo el sistema
    if siniiga_limpio is not None:
        q_siniiga = db.query(Animal).filter(Animal.siniiga == siniiga_limpio)
        if animal_id_actual is not None:
            q_siniiga = q_siniiga.filter(Animal.animal_id != animal_id_actual)
        if q_siniiga.first() is not None:
            raise ErrorAnimal(f'El chip SINIIGA {siniiga_limpio} ya esta registrado en otro animal.')

    _validar_parentesco(
        db=db,
        rancho_id=rancho_id,
        animal_id_actual=animal_id_actual,
        madre_id=madre_id,
        padre_id=padre_id,
    )

    return {
        'folio': folio_limpio,
        'arete': arete_limpio,
        'siniiga': siniiga_limpio,
        'raza_id': raza_id,
        'corral_id': corral_id,
        'sexo': sexo_limpio,
        'color': (color or '').strip() or None,
        'fecha_nacimiento': fecha_nacimiento,
        'madre_id': madre_id,
        'padre_id': padre_id,
        'etapa': (etapa or '').strip() or None,
        'estado_reproductivo': (estado_reproductivo or '').strip() or None,
        'motivo_ingreso': motivo_limpio,
        'criador': (criador or '').strip() or None,
        'propietario': (propietario or '').strip() or None,
        'foto_url': (foto_url or '').strip() or None,
        'campeonatos': (campeonatos or '').strip() or None,
    }


def _aplicar_filtros_base_inventario(
    consulta,
    rancho_id: uuid.UUID,
    busqueda: str | None = None,
    corral_id: uuid.UUID | None = None,
    estado_reproductivo: str | None = None,
    sexo: str | None = None,
):
    """Filtra animales activos del rancho por busqueda (arete/SINIIGA/folio), lote y estado."""
    consulta = consulta.filter(
        Animal.rancho_id == rancho_id,
        Animal.estado == 'activo',
    )

    sexo_limpio = (sexo or '').strip().lower()
    if sexo_limpio in SEXOS:
        consulta = consulta.filter(Animal.sexo == sexo_limpio)

    if corral_id is not None:
        consulta = consulta.filter(Animal.corral_id == corral_id)

    estado_rep_limpio = (estado_reproductivo or '').strip().lower()
    if estado_rep_limpio:
        consulta = consulta.filter(
            or_(
                func.lower(func.coalesce(Animal.estado_reproductivo, '')) == estado_rep_limpio,
                func.lower(func.coalesce(Animal.etapa, '')) == estado_rep_limpio,
            )
        )

    termino = (busqueda or '').strip()
    if termino:
        patron = f'%{termino}%'
        consulta = consulta.filter(
            or_(
                Animal.arete.ilike(patron),
                Animal.siniiga.ilike(patron),
                Animal.folio.ilike(patron),
            )
        )

    return consulta


def obtener_contadores_inventario(
    db: Session,
    rancho: Rancho,
    busqueda: str | None = None,
    corral_id: uuid.UUID | None = None,
    estado_reproductivo: str | None = None,
) -> dict[str, int]:
    """Calcula en una sola consulta SQL los contadores de Hembras, Sementales y Crias activos."""
    dias_destete = rancho.dias_destete or 75
    cond_cria = _expresion_es_cria(dias_destete=dias_destete)

    q = db.query(
        func.count(Animal.animal_id).label('total'),
        func.coalesce(func.sum(case((cond_cria, 1), else_=0)), 0).label('crias'),
        func.coalesce(
            func.sum(case((and_(not_(cond_cria), Animal.sexo == 'hembra'), 1), else_=0)),
            0,
        ).label('hembras'),
        func.coalesce(
            func.sum(case((and_(not_(cond_cria), Animal.sexo == 'macho'), 1), else_=0)),
            0,
        ).label('sementales'),
    )
    q = _aplicar_filtros_base_inventario(
        q,
        rancho_id=rancho.rancho_id,
        busqueda=busqueda,
        corral_id=corral_id,
        estado_reproductivo=estado_reproductivo,
    )
    fila = q.one()
    hembras = int(fila.hembras or 0)
    sementales = int(fila.sementales or 0)
    crias = int(fila.crias or 0)
    return {
        'hembras': hembras,
        'sementales': sementales,
        'crias': crias,
        'total_activos': hembras + sementales + crias,
    }


def listar_estados_inventario_rancho(db: Session, rancho_id: uuid.UUID) -> list[str]:
    """Devuelve los valores distintos de estado reproductivo / etapa de los animales activos."""
    filas = (
        db.query(Animal.estado_reproductivo, Animal.etapa)
        .filter(Animal.rancho_id == rancho_id, Animal.estado == 'activo')
        .distinct()
        .all()
    )
    valores: set[str] = set()
    for est_rep, etapa in filas:
        if est_rep and est_rep.strip():
            valores.add(est_rep.strip())
        if etapa and etapa.strip():
            valores.add(etapa.strip())
    return sorted(valores, key=lambda s: s.lower())


def consultar_inventario_paginado(
    db: Session,
    rancho: Rancho,
    categoria: str = 'hembras',
    busqueda: str | None = None,
    corral_id: uuid.UUID | None = None,
    estado_reproductivo: str | None = None,
    pagina: int = 1,
    por_pagina: int = POR_PAGINA_DEFECTO,
) -> dict:
    """Consulta el inventario activo filtrado por pestana (hembras/sementales/crias) con paginacion."""
    cat_limpia = (categoria or 'hembras').strip().lower()
    if cat_limpia not in CATEGORIAS_INVENTARIO:
        cat_limpia = 'hembras'

    pag_actual = max(1, int(pagina or 1))
    limite = max(1, min(int(por_pagina or POR_PAGINA_DEFECTO), POR_PAGINA_MAXIMO))
    dias_destete = rancho.dias_destete or 75

    contadores = obtener_contadores_inventario(
        db=db,
        rancho=rancho,
        busqueda=busqueda,
        corral_id=corral_id,
        estado_reproductivo=estado_reproductivo,
    )

    cond_cria = _expresion_es_cria(dias_destete=dias_destete)
    q_items = db.query(Animal).options(
        joinedload(Animal.raza),
        joinedload(Animal.corral),
    )
    q_items = _aplicar_filtros_base_inventario(
        q_items,
        rancho_id=rancho.rancho_id,
        busqueda=busqueda,
        corral_id=corral_id,
        estado_reproductivo=estado_reproductivo,
    )

    if cat_limpia == 'crias':
        q_items = q_items.filter(cond_cria)
    elif cat_limpia == 'hembras':
        q_items = q_items.filter(not_(cond_cria), Animal.sexo == 'hembra')
    else:  # sementales
        q_items = q_items.filter(not_(cond_cria), Animal.sexo == 'macho')

    total_categoria = contadores[cat_limpia]
    total_paginas = max(1, math.ceil(total_categoria / limite)) if total_categoria > 0 else 1
    if pag_actual > total_paginas:
        pag_actual = total_paginas

    offset = (pag_actual - 1) * limite
    registros = (
        q_items.order_by(Animal.folio.asc(), Animal.creado_en.desc())
        .offset(offset)
        .limit(limite)
        .all()
    )

    items = []
    for a in registros:
        _, _, edad_texto = calcular_edad_meses_dias(a.fecha_nacimiento)
        items.append({
            'animal_id': a.animal_id,
            'folio': a.folio,
            'arete': a.arete,
            'siniiga': a.siniiga,
            'sexo': a.sexo,
            'categoria': cat_limpia,
            'raza_nombre': a.raza.nombre if a.raza is not None else None,
            'corral_id': a.corral_id,
            'corral_nombre': a.corral.nombre if a.corral is not None else None,
            'etapa': a.etapa,
            'estado_reproductivo': a.estado_reproductivo,
            'edad_texto': edad_texto,
        })

    inicio_rango = offset + 1 if items else 0
    fin_rango = offset + len(items)

    return {
        'categoria': cat_limpia,
        'contadores': contadores,
        'pagina': pag_actual,
        'por_pagina': limite,
        'total': total_categoria,
        'total_paginas': total_paginas,
        'inicio_rango': inicio_rango,
        'fin_rango': fin_rango,
        'items': items,
    }


def listar_animales_rancho(
    db: Session,
    rancho_id: uuid.UUID,
    sexo: str | None = None,
    busqueda: str | None = None,
    corral_id: uuid.UUID | None = None,
    estado_reproductivo: str | None = None,
    limite: int | None = None,
    offset: int = 0,
) -> list[Animal]:
    """Lista los animales activos del rancho con eager loading para evitar consultas N+1."""
    consulta = db.query(Animal).options(
        joinedload(Animal.raza),
        joinedload(Animal.corral),
        joinedload(Animal.madre),
        joinedload(Animal.padre),
    )
    consulta = _aplicar_filtros_base_inventario(
        consulta,
        rancho_id=rancho_id,
        busqueda=busqueda,
        corral_id=corral_id,
        estado_reproductivo=estado_reproductivo,
        sexo=sexo,
    )
    consulta = consulta.order_by(Animal.folio.asc(), Animal.creado_en.desc())
    if offset:
        consulta = consulta.offset(offset)
    if limite is not None:
        consulta = consulta.limit(limite)
    return consulta.all()


def listar_candidatos_parentesco(
    db: Session,
    rancho_id: uuid.UUID,
    excluir_animal_id: uuid.UUID | None = None,
) -> tuple[list[Animal], list[Animal]]:
    """Devuelve (hembras_madres, machos_padres) activos del mismo rancho para los selectores."""
    consulta = db.query(Animal).filter(
        Animal.rancho_id == rancho_id,
        Animal.estado == 'activo',
    )
    if excluir_animal_id is not None:
        consulta = consulta.filter(Animal.animal_id != excluir_animal_id)
    todos = consulta.order_by(Animal.folio.asc()).all()
    madres = [a for a in todos if a.sexo == 'hembra']
    padres = [a for a in todos if a.sexo == 'macho']
    return madres, padres


def obtener_animal_del_rancho(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id: uuid.UUID,
) -> Animal:
    """Obtiene un animal verificando que pertenezca al rancho activo."""
    animal = db.query(Animal).filter(
        Animal.animal_id == animal_id,
        Animal.rancho_id == rancho_id,
    ).first()
    if animal is None:
        raise AnimalNoEncontrado('No se encontro el animal en este rancho.')
    return animal


def crear_animal(
    db: Session,
    rancho_id: uuid.UUID,
    **campos,
) -> Animal:
    """Da de alta un nuevo ovino activo en el rancho."""
    datos = _validar_y_preparar_datos(
        db=db,
        rancho_id=rancho_id,
        animal_id_actual=None,
        **campos,
    )
    animal = Animal(rancho_id=rancho_id, estado='activo', **datos)
    db.add(animal)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ErrorAnimal('No se pudo guardar el animal: folio, arete o SINIIGA duplicado.') from exc
    db.refresh(animal)
    return animal


def actualizar_animal(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id: uuid.UUID,
    **campos,
) -> Animal:
    """Actualiza los datos de la ficha individual de un animal existente."""
    animal = obtener_animal_del_rancho(db, rancho_id, animal_id)
    datos = _validar_y_preparar_datos(
        db=db,
        rancho_id=rancho_id,
        animal_id_actual=animal.animal_id,
        **campos,
    )
    for clave, valor in datos.items():
        setattr(animal, clave, valor)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ErrorAnimal('No se pudo actualizar el animal: folio, arete o SINIIGA duplicado.') from exc
    db.refresh(animal)
    return animal


def construir_ficha_animal(animal: Animal) -> dict:
    """Construye el diccionario completo de la ficha ('acta de nacimiento') con edad y parentesco."""
    edad_meses, edad_dias, edad_texto = calcular_edad_meses_dias(animal.fecha_nacimiento)

    if animal.madre is not None:
        madre_etiqueta = f'Folio {animal.madre.folio}' + (f' · Arete {animal.madre.arete}' if animal.madre.arete else '')
    else:
        madre_etiqueta = 'Externo / Desconocido'

    if animal.padre is not None:
        padre_etiqueta = f'Folio {animal.padre.folio}' + (f' · Arete {animal.padre.arete}' if animal.padre.arete else '')
    else:
        padre_etiqueta = 'Externo / Desconocido'

    return {
        'animal_id': animal.animal_id,
        'rancho_id': animal.rancho_id,
        'corral_id': animal.corral_id,
        'corral_nombre': animal.corral.nombre if animal.corral is not None else None,
        'folio': animal.folio,
        'arete': animal.arete,
        'siniiga': animal.siniiga,
        'raza_id': animal.raza_id,
        'raza_nombre': animal.raza.nombre if animal.raza is not None else None,
        'sexo': animal.sexo,
        'color': animal.color,
        'fecha_nacimiento': animal.fecha_nacimiento,
        'edad_meses': edad_meses,
        'edad_dias': edad_dias,
        'edad_texto': edad_texto,
        'madre_id': animal.madre_id,
        'madre_etiqueta': madre_etiqueta,
        'padre_id': animal.padre_id,
        'padre_etiqueta': padre_etiqueta,
        'estado': animal.estado,
        'etapa': animal.etapa,
        'estado_reproductivo': animal.estado_reproductivo,
        'motivo_ingreso': animal.motivo_ingreso,
        'criador': animal.criador,
        'propietario': animal.propietario,
        'foto_url': animal.foto_url,
        'campeonatos': animal.campeonatos,
        'creado_en': animal.creado_en,
    }
