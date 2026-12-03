"""Logica de negocio para registro, autenticacion y usuarios semilla."""
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import hashear_contrasena, verificar_contrasena
from app.models.asociacion import Asociacion
from app.models.rancho import Rancho
from app.models.usuario import ROLES, Usuario


class ErrorAutenticacion(ValueError):
    """Error de validacion en registro o inicio de sesion."""


USUARIOS_SEMILLA = [
    {
        'nombre': 'Samuel Gonzalez (Productor)',
        'correo': 'productor@corralito.mx',
        'contrasena': 'Productor123!',
        'rol': 'productor',
        'usa_rancho': True,
        'usa_asociacion': True,
    },
    {
        'nombre': 'Juan Carlos (Trabajador)',
        'correo': 'trabajador@corralito.mx',
        'contrasena': 'Trabajador123!',
        'rol': 'trabajador',
        'usa_rancho': True,
        'usa_asociacion': False,
    },
    {
        'nombre': 'Asociacion Ovinocultores Jalisco',
        'correo': 'asociacion@corralito.mx',
        'contrasena': 'Asociacion123!',
        'rol': 'asociacion',
        'usa_rancho': False,
        'usa_asociacion': True,
    },
    {
        'nombre': 'MVZ Elena Ramirez (Tecnico)',
        'correo': 'tecnico@corralito.mx',
        'contrasena': 'Tecnico123!',
        'rol': 'tecnico',
        'usa_rancho': False,
        'usa_asociacion': True,
    },
]


def normalizar_correo(correo: str) -> str:
    """Limpia espacios y convierte el correo a minusculas."""
    return correo.strip().lower()


def autenticar_usuario(db: Session, correo: str, contrasena: str) -> Usuario | None:
    """Verifica correo y contrasena contra el hash bcrypt guardado."""
    correo_limpio = normalizar_correo(correo)
    if not correo_limpio or not contrasena:
        return None
    usuario = db.query(Usuario).filter(
        func.lower(Usuario.correo) == correo_limpio,
        Usuario.activo.is_(True),
    ).first()
    if usuario is None:
        return None
    if not verificar_contrasena(contrasena, usuario.contrasena_hash):
        return None
    return usuario


def registrar_usuario(
    db: Session,
    nombre: str,
    correo: str,
    contrasena: str,
    rol: str = 'productor',
    nombre_rancho: str | None = None,
    rancho_id: uuid.UUID | None = None,
    asociacion_id: uuid.UUID | None = None,
) -> Usuario:
    """Crea un usuario nuevo con contrasena hasheada en bcrypt.

    Si el rol es 'productor' y no se pasa rancho_id, crea su rancho inicial
    para garantizar aislamiento de datos desde el primer ingreso.
    """
    nombre_limpio = nombre.strip()
    correo_limpio = normalizar_correo(correo)
    rol_limpio = rol.strip().lower()

    if len(nombre_limpio) < 2:
        raise ErrorAutenticacion('El nombre debe tener al menos 2 caracteres.')
    if '@' not in correo_limpio or len(correo_limpio) < 5:
        raise ErrorAutenticacion('Ingresa un correo electronico valido.')
    if len(contrasena) < 6:
        raise ErrorAutenticacion('La contrasena debe tener al menos 6 caracteres.')
    if rol_limpio not in ROLES:
        raise ErrorAutenticacion(f'Rol invalido. Debe ser uno de: {", ".join(ROLES)}.')

    existente = db.query(Usuario).filter(func.lower(Usuario.correo) == correo_limpio).first()
    if existente is not None:
        raise ErrorAutenticacion('Ya existe una cuenta registrada con ese correo.')

    rancho_asignado = rancho_id
    if rol_limpio == 'productor' and rancho_asignado is None:
        titulo_rancho = (nombre_rancho or '').strip() or f'Rancho de {nombre_limpio}'
        nuevo_rancho = Rancho(
            nombre=titulo_rancho,
            propietario=nombre_limpio,
            asociacion_id=asociacion_id,
        )
        db.add(nuevo_rancho)
        db.flush()
        rancho_asignado = nuevo_rancho.rancho_id

    usuario = Usuario(
        nombre=nombre_limpio,
        correo=correo_limpio,
        contrasena_hash=hashear_contrasena(contrasena),
        rol=rol_limpio,
        rancho_id=rancho_asignado,
        asociacion_id=asociacion_id,
        activo=True,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


def sembrar_usuarios_prueba(db: Session) -> list[Usuario]:
    """Crea la asociacion, el rancho de prueba y los 4 usuarios semilla (uno por rol).

    Es idempotente: si ya existen, no los duplica.
    """
    asociacion = db.query(Asociacion).filter(
        Asociacion.nombre == 'Asociacion Ovinocultores de Jalisco'
    ).first()
    if asociacion is None:
        asociacion = Asociacion(nombre='Asociacion Ovinocultores de Jalisco')
        db.add(asociacion)
        db.flush()

    rancho = db.query(Rancho).filter(
        Rancho.nombre == 'Rancho La Esperanza',
        Rancho.asociacion_id == asociacion.asociacion_id,
    ).first()
    if rancho is None:
        rancho = Rancho(
            nombre='Rancho La Esperanza',
            domicilio='Camino Real a Los Altos km 4.5',
            municipio='Zapotlanejo',
            estado_geografico='Jalisco',
            propietario='Samuel Gonzalez',
            asociacion_id=asociacion.asociacion_id,
        )
        db.add(rancho)
        db.flush()

    creados_o_existentes: list[Usuario] = []
    for datos in USUARIOS_SEMILLA:
        usuario = db.query(Usuario).filter(
            func.lower(Usuario.correo) == datos['correo']
        ).first()
        if usuario is None:
            usuario = Usuario(
                nombre=datos['nombre'],
                correo=datos['correo'],
                contrasena_hash=hashear_contrasena(datos['contrasena']),
                rol=datos['rol'],
                rancho_id=rancho.rancho_id if datos['usa_rancho'] else None,
                asociacion_id=asociacion.asociacion_id if datos['usa_asociacion'] else None,
                activo=True,
            )
            db.add(usuario)
            db.flush()
        creados_o_existentes.append(usuario)

    db.commit()
    return creados_o_existentes
