"""Logica de negocio para alta, consulta y edicion de ranchos con aislamiento por productor."""
import uuid

from sqlalchemy.orm import Session

from app.models.asociacion import Asociacion
from app.models.rancho import Rancho
from app.models.usuario import Usuario


class ErrorRancho(ValueError):
    """Error de validacion de datos del rancho."""


class PermisoRanchoDenegado(PermissionError):
    """El usuario intenta ver o modificar un rancho que no le pertenece."""


def listar_asociaciones(db: Session) -> list[Asociacion]:
    """Devuelve el catalogo de asociaciones ordenadas por nombre."""
    return db.query(Asociacion).order_by(Asociacion.nombre.asc()).all()


def listar_ranchos_usuario(db: Session, usuario: Usuario) -> list[Rancho]:
    """Devuelve los ranchos visibles para el usuario segun su rol.

    - productor / trabajador: solo su propio rancho (aislamiento estricto).
    - asociacion / tecnico: los ranchos de su asociacion (o todos si no tienen asociacion fija).
    """
    if usuario.rol in ('productor', 'trabajador'):
        if usuario.rancho_id is None:
            return []
        rancho = db.query(Rancho).filter(
            Rancho.rancho_id == usuario.rancho_id,
            Rancho.activo.is_(True),
        ).first()
        return [rancho] if rancho is not None else []

    consulta = db.query(Rancho).filter(Rancho.activo.is_(True))
    if usuario.asociacion_id is not None:
        consulta = consulta.filter(Rancho.asociacion_id == usuario.asociacion_id)
    return consulta.order_by(Rancho.nombre.asc()).all()


def obtener_rancho_autorizado(
    db: Session,
    usuario: Usuario,
    rancho_id: uuid.UUID,
) -> Rancho | None:
    """Obtiene un rancho validando que el usuario tenga permiso para verlo.

    Lanza PermisoRanchoDenegado si un productor/trabajador intenta acceder al rancho de otro.
    """
    if usuario.rol in ('productor', 'trabajador'):
        if usuario.rancho_id != rancho_id:
            raise PermisoRanchoDenegado('No tienes permiso para ver o editar este rancho.')

    rancho = db.query(Rancho).filter(
        Rancho.rancho_id == rancho_id,
        Rancho.activo.is_(True),
    ).first()
    if rancho is None:
        return None

    if usuario.rol in ('asociacion', 'tecnico') and usuario.asociacion_id is not None:
        if rancho.asociacion_id != usuario.asociacion_id:
            raise PermisoRanchoDenegado('Este rancho pertenece a otra asociacion.')

    return rancho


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
