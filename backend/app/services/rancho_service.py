"""Logica de negocio para ranchos, aislamiento por productor y selector multi-rancho."""
import uuid

from sqlalchemy.orm import Session

from app.core.security import ROLES_MULTI_RANCHO
from app.models.animal import Animal
from app.models.asociacion import Asociacion
from app.models.nacimiento import Nacimiento
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.models.usuario import Usuario


class ErrorRancho(ValueError):
    """Error de validacion de datos del rancho."""


class PermisoRanchoDenegado(PermissionError):
    """El usuario intenta ver, seleccionar o modificar un rancho sin permisos."""


class RanchoNoEncontrado(LookupError):
    """El rancho solicitado no existe o esta inactivo."""


def listar_asociaciones(db: Session) -> list[Asociacion]:
    """Devuelve el catalogo de asociaciones ordenadas por nombre."""
    return db.query(Asociacion).order_by(Asociacion.nombre.asc()).all()


def listar_ranchos_usuario(db: Session, usuario: Usuario) -> list[Rancho]:
    """Devuelve los ranchos visibles para el usuario segun su rol.

    - productor / trabajador: solo su propio rancho (aislamiento estricto).
    - asociacion / tecnico: unicamente los ranchos afiliados a su asociacion.
    """
    if usuario.rol not in ROLES_MULTI_RANCHO:
        if usuario.rancho_id is None:
            return []
        rancho = db.query(Rancho).filter(
            Rancho.rancho_id == usuario.rancho_id,
            Rancho.activo.is_(True),
        ).first()
        return [rancho] if rancho is not None else []

    if usuario.asociacion_id is None:
        return []

    return (
        db.query(Rancho)
        .filter(
            Rancho.asociacion_id == usuario.asociacion_id,
            Rancho.activo.is_(True),
        )
        .order_by(Rancho.nombre.asc())
        .all()
    )


def obtener_rancho_autorizado(
    db: Session,
    usuario: Usuario,
    rancho_id: uuid.UUID,
) -> Rancho | None:
    """Obtiene un rancho validando permisos en el servidor.

    - productor/trabajador: solo su propio rancho_id (403 en otro caso).
    - asociacion/tecnico: solo ranchos afiliados a su asociacion_id (403 en otro caso).
    """
    if usuario.rol not in ROLES_MULTI_RANCHO:
        if usuario.rancho_id != rancho_id:
            raise PermisoRanchoDenegado('No tienes permiso para ver o editar este rancho.')

    rancho = db.query(Rancho).filter(
        Rancho.rancho_id == rancho_id,
        Rancho.activo.is_(True),
    ).first()
    if rancho is None:
        return None

    if usuario.rol in ROLES_MULTI_RANCHO:
        if usuario.asociacion_id is None or rancho.asociacion_id != usuario.asociacion_id:
            raise PermisoRanchoDenegado('Este rancho no esta afiliado a tu asociacion.')

    return rancho


def validar_seleccion_rancho_activo(
    db: Session,
    usuario: Usuario,
    rancho_id: uuid.UUID,
) -> Rancho:
    """Valida en el servidor que el usuario pueda activar el rancho solicitado.

    - Un productor o trabajador nunca puede cambiar de rancho (403).
    - Un tecnico o asociacion solo puede activar ranchos afiliados a su asociacion (403 si es de otra).
    """
    if usuario.rol not in ROLES_MULTI_RANCHO:
        raise PermisoRanchoDenegado('Solo los roles asociacion y tecnico pueden cambiar de rancho activo.')

    rancho = db.query(Rancho).filter(
        Rancho.rancho_id == rancho_id,
        Rancho.activo.is_(True),
    ).first()
    if rancho is None:
        raise RanchoNoEncontrado('El rancho seleccionado no existe o esta inactivo.')

    if usuario.asociacion_id is None or rancho.asociacion_id != usuario.asociacion_id:
        raise PermisoRanchoDenegado('No tienes permiso para seleccionar un rancho de otra asociacion.')

    return rancho


def obtener_resumen_rancho(db: Session, rancho: Rancho) -> dict:
    """Devuelve los animales activos, partos (nacimientos) y pesajes del rancho activo."""
    animales = (
        db.query(Animal)
        .filter(
            Animal.rancho_id == rancho.rancho_id,
            Animal.estado == 'activo',
        )
        .order_by(Animal.folio.asc())
        .all()
    )

    nacimientos = (
        db.query(Nacimiento)
        .filter(Nacimiento.rancho_id == rancho.rancho_id)
        .order_by(Nacimiento.fecha_parto.desc(), Nacimiento.creado_en.desc())
        .all()
    )

    pesajes = (
        db.query(Pesaje)
        .filter(Pesaje.rancho_id == rancho.rancho_id)
        .order_by(Pesaje.fecha.desc(), Pesaje.creado_en.desc())
        .all()
    )

    # Mapa auxiliar de folios por animal_id para mostrar etiquetas legibles
    todos_animales = (
        db.query(Animal.animal_id, Animal.folio)
        .filter(Animal.rancho_id == rancho.rancho_id)
        .all()
    )
    folios_por_id = {aid: folio for aid, folio in todos_animales}

    partos_lista = [
        {
            'nacimiento_id': n.nacimiento_id,
            'madre_id': n.madre_id,
            'madre_folio': folios_por_id.get(n.madre_id, 'Sin folio'),
            'fecha_parto': n.fecha_parto,
            'crias_nacidas': n.crias_nacidas,
            'crias_vivas': n.crias_vivas,
            'observaciones': n.observaciones,
        }
        for n in nacimientos
    ]

    pesajes_lista = [
        {
            'pesaje_id': p.pesaje_id,
            'animal_id': p.animal_id,
            'animal_folio': folios_por_id.get(p.animal_id, 'Sin folio'),
            'fecha': p.fecha,
            'peso_kg': p.peso_kg,
            'tipo': p.tipo,
        }
        for p in pesajes
    ]

    return {
        'rancho': rancho,
        'animales': animales,
        'partos': partos_lista,
        'pesajes': pesajes_lista,
    }


def _validar_campos_rancho(
    db: Session,
    nombre: str,
    domicilio: str | None,
    municipio: str | None,
    estado_geografico: str | None,
    propietario: str | None,
    asociacion_id: uuid.UUID | None,
    dias_destete: int,
) -> dict:
    """Limpia y valida los campos de alta/edicion de un rancho."""
    nombre_limpio = (nombre or '').strip()
    if len(nombre_limpio) < 2:
        raise ErrorRancho('El nombre del rancho debe tener al menos 2 caracteres.')

    if dias_destete is None or int(dias_destete) <= 0:
        raise ErrorRancho('Los dias de destete deben ser mayores a 0.')

    if asociacion_id is not None:
        asoc = db.query(Asociacion).filter(Asociacion.asociacion_id == asociacion_id).first()
        if asoc is None:
            raise ErrorRancho('La asociacion seleccionada no existe.')

    return {
        'nombre': nombre_limpio,
        'domicilio': (domicilio or '').strip() or None,
        'municipio': (municipio or '').strip() or None,
        'estado_geografico': (estado_geografico or '').strip() or None,
        'propietario': (propietario or '').strip() or None,
        'asociacion_id': asociacion_id,
        'dias_destete': int(dias_destete),
    }


def crear_rancho_para_productor(
    db: Session,
    usuario: Usuario,
    nombre: str,
    domicilio: str | None = None,
    municipio: str | None = None,
    estado_geografico: str | None = None,
    propietario: str | None = None,
    asociacion_id: uuid.UUID | None = None,
    dias_destete: int = 75,
) -> Rancho:
    """Da de alta el rancho unico de un productor (un rancho por productor)."""
    if usuario.rol != 'productor':
        raise PermisoRanchoDenegado('Solo un usuario con rol productor puede dar de alta su rancho.')

    if usuario.rancho_id is not None:
        existente = db.query(Rancho).filter(Rancho.rancho_id == usuario.rancho_id).first()
        if existente is not None:
            raise ErrorRancho('Ya tienes un rancho registrado. Solo se permite un rancho por productor.')

    datos = _validar_campos_rancho(
        db=db,
        nombre=nombre,
        domicilio=domicilio,
        municipio=municipio,
        estado_geografico=estado_geografico,
        propietario=propietario or usuario.nombre,
        asociacion_id=asociacion_id,
        dias_destete=dias_destete,
    )

    rancho = Rancho(**datos, activo=True)
    db.add(rancho)
    db.flush()

    usuario.rancho_id = rancho.rancho_id
    if datos['asociacion_id'] is not None:
        usuario.asociacion_id = datos['asociacion_id']

    db.commit()
    db.refresh(rancho)
    return rancho


def actualizar_rancho_productor(
    db: Session,
    usuario: Usuario,
    rancho_id: uuid.UUID,
    nombre: str,
    domicilio: str | None = None,
    municipio: str | None = None,
    estado_geografico: str | None = None,
    propietario: str | None = None,
    asociacion_id: uuid.UUID | None = None,
    dias_destete: int = 75,
) -> Rancho:
    """Actualiza los datos del rancho propio del productor."""
    if usuario.rol != 'productor':
        raise PermisoRanchoDenegado('Solo el productor dueno puede editar los datos del rancho.')

    if usuario.rancho_id != rancho_id:
        raise PermisoRanchoDenegado('No tienes permiso para editar el rancho de otro productor.')

    rancho = db.query(Rancho).filter(
        Rancho.rancho_id == rancho_id,
        Rancho.activo.is_(True),
    ).first()
    if rancho is None:
        raise ErrorRancho('No se encontro el rancho especificado.')

    datos = _validar_campos_rancho(
        db=db,
        nombre=nombre,
        domicilio=domicilio,
        municipio=municipio,
        estado_geografico=estado_geografico,
        propietario=propietario,
        asociacion_id=asociacion_id,
        dias_destete=dias_destete,
    )

    for campo, valor in datos.items():
        setattr(rancho, campo, valor)

    usuario.asociacion_id = datos['asociacion_id']
    db.commit()
    db.refresh(rancho)
    return rancho
