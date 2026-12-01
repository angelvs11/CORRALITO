"""Logica de negocio para cuentas rama (trabajadores) y permisos definidos por el dueno."""
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import hashear_contrasena
from app.models.animal import Animal
from app.models.usuario import Usuario
from app.services.auth_service import normalizar_correo


class ErrorEquipo(ValueError):
    """Error de validacion en datos de trabajador o captura."""


class PermisoEquipoDenegado(PermissionError):
    """El usuario no tiene permisos para administrar cuentas rama de ese rancho."""


class TrabajadorNoEncontrado(LookupError):
    """La cuenta rama no existe o no pertenece al rancho del productor."""


def _exigir_dueno_con_rancho(dueno: Usuario) -> uuid.UUID:
    """Valida en el servidor que el usuario sea productor y tenga un rancho asignado."""
    if dueno.rol != 'productor':
        raise PermisoEquipoDenegado('Solo el productor dueno del rancho puede administrar su equipo.')
    if dueno.rancho_id is None:
        raise ErrorEquipo('Primero debes registrar tu rancho en Mi rancho antes de crear cuentas rama.')
    return dueno.rancho_id


def listar_trabajadores_rancho(db: Session, dueno: Usuario) -> list[Usuario]:
    """Devuelve todas las cuentas rama (activas e inactivas) ligadas al rancho del dueno."""
    rancho_id = _exigir_dueno_con_rancho(dueno)
    return (
        db.query(Usuario)
        .filter(
            Usuario.rancho_id == rancho_id,
            Usuario.rol == 'trabajador',
        )
        .order_by(Usuario.activo.desc(), Usuario.creado_en.asc())
        .all()
    )


def _obtener_trabajador_del_rancho(
    db: Session,
    dueno: Usuario,
    trabajador_id: uuid.UUID,
) -> Usuario:
    """Busca un trabajador verificando que pertenezca exactamente al rancho del dueno."""
    rancho_id = _exigir_dueno_con_rancho(dueno)
    trabajador = db.query(Usuario).filter(
        Usuario.usuario_id == trabajador_id,
        Usuario.rol == 'trabajador',
    ).first()
    if trabajador is None:
        raise TrabajadorNoEncontrado('No se encontro la cuenta del trabajador.')
    if trabajador.rancho_id != rancho_id:
        raise PermisoEquipoDenegado('No tienes permiso para modificar trabajadores de otro rancho.')
    return trabajador


def crear_cuenta_rama(
    db: Session,
    dueno: Usuario,
    nombre: str,
    correo: str,
    contrasena: str,
    permiso_ver: bool = True,
    permiso_capturar: bool = True,
    permiso_editar: bool = False,
    permiso_exportar: bool = False,
) -> Usuario:
    """Crea una cuenta rama (rol='trabajador') ligada al rancho del dueno con sus permisos."""
    rancho_id = _exigir_dueno_con_rancho(dueno)

    nombre_limpio = (nombre or '').strip()
    correo_limpio = normalizar_correo(correo or '')

    if len(nombre_limpio) < 2:
        raise ErrorEquipo('El nombre del trabajador debe tener al menos 2 caracteres.')
    if '@' not in correo_limpio or len(correo_limpio) < 5:
        raise ErrorEquipo('Ingresa un correo electronico valido para el trabajador.')
    if len(contrasena or '') < 6:
        raise ErrorEquipo('La contrasena debe tener al menos 6 caracteres.')

    existente = db.query(Usuario).filter(func.lower(Usuario.correo) == correo_limpio).first()
    if existente is not None:
        raise ErrorEquipo('Ya existe una cuenta registrada con ese correo.')

    trabajador = Usuario(
        nombre=nombre_limpio,
        correo=correo_limpio,
        contrasena_hash=hashear_contrasena(contrasena),
        rol='trabajador',
        rancho_id=rancho_id,
        asociacion_id=dueno.asociacion_id,
        permiso_ver=bool(permiso_ver),
        permiso_capturar=bool(permiso_capturar),
        permiso_editar=bool(permiso_editar),
        permiso_exportar=bool(permiso_exportar),
        activo=True,
    )
    db.add(trabajador)
    db.commit()
    db.refresh(trabajador)
    return trabajador


def actualizar_permisos_trabajador(
    db: Session,
    dueno: Usuario,
    trabajador_id: uuid.UUID,
    permiso_ver: bool,
    permiso_capturar: bool,
    permiso_editar: bool,
    permiso_exportar: bool,
) -> Usuario:
    """Actualiza los 4 permisos (ver, capturar, editar, exportar) de una cuenta rama."""
    trabajador = _obtener_trabajador_del_rancho(db, dueno, trabajador_id)
    trabajador.permiso_ver = bool(permiso_ver)
    trabajador.permiso_capturar = bool(permiso_capturar)
    trabajador.permiso_editar = bool(permiso_editar)
    trabajador.permiso_exportar = bool(permiso_exportar)
    db.commit()
    db.refresh(trabajador)
    return trabajador


def cambiar_estado_trabajador(
    db: Session,
    dueno: Usuario,
    trabajador_id: uuid.UUID,
    activo: bool,
) -> Usuario:
    """Activa o desactiva una cuenta rama del rancho del dueno."""
    trabajador = _obtener_trabajador_del_rancho(db, dueno, trabajador_id)
    trabajador.activo = bool(activo)
    db.commit()
    db.refresh(trabajador)
    return trabajador


def registrar_animal_en_rancho(
    db: Session,
    rancho_id: uuid.UUID,
    folio: str,
    sexo: str,
    arete: str | None = None,
    etapa: str | None = None,
) -> Animal:
    """Guarda un animal directamente en el rancho para que sea visible de inmediato al dueno."""
    folio_limpio = (folio or '').strip()
    sexo_limpio = (sexo or '').strip().lower()
    arete_limpio = (arete or '').strip() or None
    etapa_limpia = (etapa or '').strip() or None

    if not folio_limpio:
        raise ErrorEquipo('El folio del animal es obligatorio.')
    if sexo_limpio not in ('hembra', 'macho'):
        raise ErrorEquipo('El sexo debe ser hembra o macho.')

    duplicado = db.query(Animal).filter(
        Animal.rancho_id == rancho_id,
        Animal.folio == folio_limpio,
    ).first()
    if duplicado is not None:
        raise ErrorEquipo(f'Ya existe un animal con el folio {folio_limpio} en este rancho.')

    animal = Animal(
        rancho_id=rancho_id,
        folio=folio_limpio,
        sexo=sexo_limpio,
        arete=arete_limpio,
        etapa=etapa_limpia,
        estado='activo',
    )
    db.add(animal)
    db.commit()
    db.refresh(animal)
    return animal


def editar_animal_en_rancho(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id: uuid.UUID,
    folio: str,
    sexo: str,
    arete: str | None = None,
    etapa: str | None = None,
) -> Animal:
    """Edita un animal existente dentro del mismo rancho."""
    animal = db.query(Animal).filter(
        Animal.animal_id == animal_id,
        Animal.rancho_id == rancho_id,
    ).first()
    if animal is None:
        raise TrabajadorNoEncontrado('Animal no encontrado en este rancho.')

    folio_limpio = (folio or '').strip()
    sexo_limpio = (sexo or '').strip().lower()
    if not folio_limpio:
        raise ErrorEquipo('El folio del animal es obligatorio.')
    if sexo_limpio not in ('hembra', 'macho'):
        raise ErrorEquipo('El sexo debe ser hembra o macho.')

    animal.folio = folio_limpio
    animal.sexo = sexo_limpio
    animal.arete = (arete or '').strip() or None
    animal.etapa = (etapa or '').strip() or None
    db.commit()
    db.refresh(animal)
    return animal
