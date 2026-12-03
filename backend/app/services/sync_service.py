"""Sincronizacion offline (AWS-06): aplica lotes de operaciones sin duplicar.

Como funciona:

- Cada operacion trae un ``id`` que genera el celular. Se guarda en
  ``operaciones_sync``; si el mismo id llega otra vez, NO se vuelve a aplicar y se
  responde ``duplicada`` (reenviar el mismo lote es seguro).
- Cada operacion se aplica en su propia transaccion: si una falla, las demas
  siguen. El resultado de cada una se responde por separado.
- El usuario y el rancho salen de la sesion, nunca del lote. Si una operacion
  trae ``rancho_id``, debe ser el rancho activo; si no, se rechaza.
- Las reglas de negocio viven en los servicios de cada modulo (por ejemplo
  ``registrar_baja``); aqui solo se llaman. Para sumar un tipo nuevo (por ejemplo
  ``nacimiento.registrar``) se escribe una funcion y se agrega a ``MANEJADORES``.

Estados: ``aplicada``, ``duplicada`` (ya estaba), ``rechazada`` (con motivo) y
``en_revision`` (reservado: lo que debe revisar la Asociacion; se usara para
partos fuera de la ventana de 30 dias cuando entre el modulo de nacimientos).
"""
import uuid
from datetime import date, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import tiene_permiso
from app.models.animal import Animal
from app.models.operacion_sync import OperacionSync
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.sync import OperacionEntrada
from app.services.bajas_service import ErrorBaja, registrar_baja


class ErrorOperacion(ValueError):
    """La operacion no se puede aplicar; el mensaje se le responde al celular."""


def _uuid(valor, campo: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(valor))
    except (ValueError, TypeError) as exc:
        raise ErrorOperacion(f'{campo}: no es un identificador valido.') from exc


def _fecha(valor, campo: str) -> date:
    try:
        return date.fromisoformat(str(valor))
    except (ValueError, TypeError) as exc:
        raise ErrorOperacion(f'{campo}: usa el formato AAAA-MM-DD.') from exc


def _aplicar_pesaje(db: Session, usuario: Usuario, rancho: Rancho, op: OperacionEntrada) -> None:
    """tipo 'pesaje.registrar': datos = animal_id, fecha, peso_kg y tipo (opcional)."""
    datos = op.datos
    animal_id = _uuid(datos.get('animal_id'), 'animal_id')
    fecha = _fecha(datos.get('fecha'), 'fecha')
    try:
        peso = float(datos.get('peso_kg'))
    except (ValueError, TypeError) as exc:
        raise ErrorOperacion('peso_kg: debe ser un numero.') from exc
    if peso <= 0:
        raise ErrorOperacion('peso_kg: debe ser mayor a 0.')
    if fecha > date.today():
        raise ErrorOperacion('fecha: no puede ser futura.')
    animal = db.query(Animal).filter(
        Animal.animal_id == animal_id, Animal.rancho_id == rancho.rancho_id).first()
    if animal is None:
        raise ErrorOperacion('No se encontro el animal en este rancho.')
    db.add(Pesaje(
        rancho_id=rancho.rancho_id, animal_id=animal.animal_id, fecha=fecha,
        peso_kg=peso, tipo=(datos.get('tipo') or None), registrado_por=usuario.usuario_id))


def _aplicar_baja(db: Session, usuario: Usuario, rancho: Rancho, op: OperacionEntrada) -> None:
    """tipo 'baja.registrar': datos como en POST /api/bajas (reusa registrar_baja)."""
    datos = op.datos
    try:
        registrar_baja(
            db, rancho.rancho_id, _uuid(datos.get('animal_id'), 'animal_id'),
            datos.get('tipo'), _fecha(datos.get('fecha'), 'fecha'),
            _uuid(datos.get('motivo_baja_id'), 'motivo_baja_id'),
            detalle=datos.get('detalle'), precio=datos.get('precio'),
            comprador=datos.get('comprador'), usuario_id=usuario.usuario_id)
    except ErrorBaja as exc:
        raise ErrorOperacion(str(exc)) from exc


# tipo -> (permiso que exige, funcion que la aplica)
MANEJADORES = {
    'pesaje.registrar': ('capturar', _aplicar_pesaje),
    'baja.registrar': ('capturar', _aplicar_baja),
}


def _resultado(op_id: uuid.UUID, estado: str, motivo: str | None = None) -> dict:
    return {'id': op_id, 'estado': estado, 'motivo': motivo}


def _nueva_bitacora(usuario: Usuario, rancho: Rancho, op: OperacionEntrada, estado: str, motivo: str | None) -> OperacionSync:
    return OperacionSync(
        operacion_id=op.id, rancho_id=rancho.rancho_id, usuario_id=usuario.usuario_id,
        tipo=op.tipo, estado=estado, motivo=motivo, datos=op.datos, capturada_en=op.capturada_en)


def _guardar_rechazo(db: Session, usuario: Usuario, rancho: Rancho, op: OperacionEntrada, motivo: str) -> dict:
    """Guarda la operacion como rechazada (para que reenviarla no la vuelva a intentar)."""
    db.rollback()
    try:
        db.add(_nueva_bitacora(usuario, rancho, op, 'rechazada', motivo))
        db.commit()
    except IntegrityError:  # otra peticion la guardo al mismo tiempo
        db.rollback()
        return _resultado(op.id, 'duplicada', motivo)
    return _resultado(op.id, 'rechazada', motivo)


def aplicar_operacion(db: Session, usuario: Usuario, rancho: Rancho, op: OperacionEntrada) -> dict:
    """Aplica UNA operacion y regresa su resultado. Nunca lanza por errores de negocio.

    La bitacora y el cambio de datos se guardan en la MISMA transaccion: o quedan los
    dos o ninguno, asi un reintento nunca duplica un registro.
    """
    existente = db.get(OperacionSync, op.id)
    if existente is not None:
        if existente.rancho_id != rancho.rancho_id:
            # El id ya lo uso otro rancho: no se revela nada de esa operacion
            return _resultado(op.id, 'rechazada', 'El id de la operacion ya esta en uso.')
        return _resultado(op.id, 'duplicada', existente.motivo)

    if op.rancho_id is not None and op.rancho_id != rancho.rancho_id:
        return _guardar_rechazo(db, usuario, rancho, op, 'La operacion es de un rancho distinto al activo.')

    manejador = MANEJADORES.get(op.tipo)
    if manejador is None:
        return _guardar_rechazo(db, usuario, rancho, op, f'Tipo de operacion no soportado: {op.tipo}.')
    permiso, aplicar = manejador
    if not tiene_permiso(usuario, permiso):
        return _guardar_rechazo(db, usuario, rancho, op, f'Tu cuenta no tiene permiso para {permiso}.')

    try:
        db.add(_nueva_bitacora(usuario, rancho, op, 'aplicada', None))
        aplicar(db, usuario, rancho, op)  # algunos servicios hacen su propio commit: guarda ambos
        db.commit()
    except ErrorOperacion as exc:
        return _guardar_rechazo(db, usuario, rancho, op, str(exc))
    except IntegrityError:  # el mismo id llego en dos peticiones a la vez
        db.rollback()
        return _resultado(op.id, 'duplicada')
    except Exception:  # un error inesperado en una operacion no tumba el lote
        return _guardar_rechazo(db, usuario, rancho, op, 'Error interno al aplicar la operacion.')
    return _resultado(op.id, 'aplicada')


def aplicar_lote(db: Session, usuario: Usuario, rancho: Rancho, operaciones: list[OperacionEntrada]) -> dict:
    """Aplica el lote en orden y arma las respuestas por operacion y el resumen."""
    resultados = []
    vistos: dict[uuid.UUID, dict] = {}
    for op in operaciones:
        if op.id in vistos:  # el mismo id dos veces dentro del mismo lote
            resultados.append(_resultado(op.id, 'duplicada', vistos[op.id]['motivo']))
            continue
        resultado = aplicar_operacion(db, usuario, rancho, op)
        vistos[op.id] = resultado
        resultados.append(resultado)

    resumen = {
        'aplicadas': sum(1 for r in resultados if r['estado'] == 'aplicada'),
        'duplicadas': sum(1 for r in resultados if r['estado'] == 'duplicada'),
        'rechazadas': sum(1 for r in resultados if r['estado'] == 'rechazada'),
        'en_revision': sum(1 for r in resultados if r['estado'] == 'en_revision'),
    }
    return {'resumen': resumen, 'resultados': resultados}
