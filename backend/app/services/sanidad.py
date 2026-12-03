"""Logica de la cartilla sanitaria (SAN-01): vacunas, vitaminas y selenio,
desparasitaciones y tratamientos.

- Una aplicacion se puede registrar a uno o varios animales (lote) a la vez.
- `fecha_proxima` programa el refuerzo; aparece en "proximas aplicaciones"
  hasta que se registra otra aplicacion del mismo tipo al animal.
- `dias_retiro`: el animal no debe venderse a rastro hasta fecha + dias_retiro.
"""
import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.evento_sanitario import VIAS_APLICACION, EventoSanitario
from app.models.tipo_evento_sanitario import TipoEventoSanitario
from app.models.usuario import Usuario

# Mismos nombres y UUID que siembra la migracion inicial (CORE-01)
TIPOS_EVENTO_BASE = ['Vacunación', 'Desparasitación', 'Vitaminas y selenio', 'Tratamiento',
                     'Cuarentena', 'Revisión veterinaria']
DIAS_AVISO = 15


class ErrorSanidad(ValueError):
    """Dato invalido al registrar un evento sanitario."""


def uuid_tipo_evento(nombre: str) -> uuid.UUID:
    """UUID estable del tipo de evento (igual al de la migracion)."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/tipos_evento_sanitario/{nombre}')


def sembrar_tipos_evento(db: Session) -> None:
    """Inserta los tipos de evento que falten (idempotente; en produccion los siembra Alembic)."""
    existentes = set(db.scalars(select(TipoEventoSanitario.nombre)))
    for nombre in TIPOS_EVENTO_BASE:
        if nombre not in existentes:
            db.add(TipoEventoSanitario(tipo_evento_sanitario_id=uuid_tipo_evento(nombre), nombre=nombre))
    db.flush()


def listar_tipos(db: Session) -> list[TipoEventoSanitario]:
    """Tipos de evento de la cartilla, en el orden del catalogo base."""
    orden = {n: i for i, n in enumerate(TIPOS_EVENTO_BASE)}
    tipos = list(db.scalars(select(TipoEventoSanitario)))
    return sorted(tipos, key=lambda t: (orden.get(t.nombre, 99), t.nombre))


def animales_activos(db: Session, rancho_id: uuid.UUID) -> list[Animal]:
    """Animales activos del rancho, para elegir a quien se aplica."""
    consulta = select(Animal).where(Animal.rancho_id == rancho_id, Animal.estado == 'activo')
    return list(db.scalars(consulta.order_by(Animal.folio)))


def _texto(valor: str | None, maximo: int) -> str | None:
    """Limpia espacios; cadena vacia -> None; recorta al largo de la columna."""
    if valor is None:
        return None
    limpio = valor.strip()
    return limpio[:maximo] or None


def registrar_aplicacion(
    db: Session,
    rancho_id: uuid.UUID,
    usuario: Usuario,
    animal_ids: list[uuid.UUID],
    tipo_evento_sanitario_id: uuid.UUID,
    fecha: date,
    hoy: date,
    producto: str | None = None,
    dosis: str | None = None,
    via_aplicacion: str | None = None,
    dias_retiro: int | None = None,
    fecha_proxima: date | None = None,
    observaciones: str | None = None,
) -> list[EventoSanitario]:
    """Registra la misma aplicacion a uno o varios animales del rancho."""
    if not animal_ids:
        raise ErrorSanidad('Elige al menos un animal.')
    if db.get(TipoEventoSanitario, tipo_evento_sanitario_id) is None:
        raise ErrorSanidad('El tipo de aplicacion no existe.')
    if fecha > hoy:
        raise ErrorSanidad('La fecha de aplicacion no puede ser futura.')
    if fecha_proxima is not None and fecha_proxima < fecha:
        raise ErrorSanidad('La proxima aplicacion debe ser despues de la fecha de aplicacion.')
    if via_aplicacion and via_aplicacion not in VIAS_APLICACION:
        raise ErrorSanidad('Forma de aplicacion invalida.')
    if dias_retiro is not None and not 0 <= dias_retiro <= 365:
        raise ErrorSanidad('Los dias de retiro deben estar entre 0 y 365.')

    ids_unicos = list(dict.fromkeys(animal_ids))
    animales = list(db.scalars(select(Animal).where(Animal.animal_id.in_(ids_unicos))))
    validos = {a.animal_id for a in animales if a.rancho_id == rancho_id and a.estado == 'activo'}
    if len(validos) != len(ids_unicos):
        raise ErrorSanidad('Algun animal no existe, no es de este rancho o ya fue dado de baja.')

    eventos = [
        EventoSanitario(
            rancho_id=rancho_id, animal_id=animal_id,
            tipo_evento_sanitario_id=tipo_evento_sanitario_id, fecha=fecha,
            producto=_texto(producto, 150), dosis=_texto(dosis, 80),
            via_aplicacion=via_aplicacion or None, dias_retiro=dias_retiro,
            fecha_proxima=fecha_proxima, observaciones=_texto(observaciones, 2000),
            registrado_por=usuario.usuario_id,
        )
        for animal_id in ids_unicos
    ]
    db.add_all(eventos)
    db.commit()
    return eventos


def evento_a_dict(evento: EventoSanitario, hoy: date | None = None) -> dict:
    """Representacion de un evento para JSON y pantallas."""
    fin_retiro = None
    if evento.dias_retiro:
        fin_retiro = evento.fecha + timedelta(days=evento.dias_retiro)
    return {
        'evento_sanitario_id': evento.evento_sanitario_id,
        'animal_id': evento.animal_id,
        'animal_folio': evento.animal.folio if evento.animal else None,
        'tipo_evento_sanitario_id': evento.tipo_evento_sanitario_id,
        'tipo': evento.tipo.nombre if evento.tipo else None,
        'fecha': evento.fecha,
        'producto': evento.producto,
        'dosis': evento.dosis,
        'via_aplicacion': evento.via_aplicacion,
        'dias_retiro': evento.dias_retiro,
        'fin_retiro': fin_retiro,
        'en_retiro': bool(fin_retiro and hoy and fin_retiro > hoy),
        'fecha_proxima': evento.fecha_proxima,
        'observaciones': evento.observaciones,
    }


def cartilla_animal(db: Session, animal: Animal, hoy: date) -> dict:
    """Historial sanitario del animal y ultima aplicacion de cada tipo."""
    eventos = list(db.scalars(
        select(EventoSanitario).where(EventoSanitario.animal_id == animal.animal_id)
        .order_by(EventoSanitario.fecha.desc(), EventoSanitario.creado_en.desc())))
    ultimas: dict[str, dict] = {}
    for ev in eventos:
        nombre = ev.tipo.nombre
        if nombre not in ultimas:
            ultimas[nombre] = {'tipo': nombre, 'ultima_fecha': ev.fecha, 'fecha_proxima': ev.fecha_proxima}
    resumen = [ultimas.get(t.nombre, {'tipo': t.nombre, 'ultima_fecha': None, 'fecha_proxima': None})
               for t in listar_tipos(db)]
    historial = [evento_a_dict(ev, hoy) for ev in eventos]
    return {
        'animal_id': animal.animal_id,
        'folio': animal.folio,
        'arete': animal.arete,
        'resumen': resumen,
        'en_retiro_hasta': max((e['fin_retiro'] for e in historial if e['en_retiro']), default=None),
        'eventos': historial,
    }


def _vigentes_con_proxima(db: Session, rancho_id: uuid.UUID) -> list[EventoSanitario]:
    """Ultimo evento de cada (animal, tipo) que tenga fecha_proxima, de animales activos."""
    consulta = (
        select(EventoSanitario).join(Animal, Animal.animal_id == EventoSanitario.animal_id)
        .where(EventoSanitario.rancho_id == rancho_id, Animal.estado == 'activo')
        .order_by(EventoSanitario.fecha.desc(), EventoSanitario.creado_en.desc())
    )
    ultimos: dict[tuple, EventoSanitario] = {}
    for ev in db.scalars(consulta):
        ultimos.setdefault((ev.animal_id, ev.tipo_evento_sanitario_id), ev)
    return [ev for ev in ultimos.values() if ev.fecha_proxima is not None]


def proximas_aplicaciones(db: Session, rancho_id: uuid.UUID, hoy: date, dias: int = DIAS_AVISO) -> list[dict]:
    """Refuerzos vencidos o que tocan en los proximos `dias` dias."""
    limite = hoy + timedelta(days=dias)
    proximas = []
    for ev in _vigentes_con_proxima(db, rancho_id):
        if ev.fecha_proxima <= limite:
            datos = evento_a_dict(ev, hoy)
            datos['dias_restantes'] = (ev.fecha_proxima - hoy).days
            datos['estado_alerta'] = 'vencida' if datos['dias_restantes'] < 0 else (
                'hoy' if datos['dias_restantes'] == 0 else 'proxima')
            proximas.append(datos)
    return sorted(proximas, key=lambda d: d['fecha_proxima'])


def animales_en_retiro(db: Session, rancho_id: uuid.UUID, hoy: date) -> list[dict]:
    """Animales activos con un producto en periodo de retiro (no vender a rastro)."""
    consulta = (
        select(EventoSanitario).join(Animal, Animal.animal_id == EventoSanitario.animal_id)
        .where(EventoSanitario.rancho_id == rancho_id, Animal.estado == 'activo',
               EventoSanitario.dias_retiro > 0)
    )
    por_animal: dict[uuid.UUID, dict] = {}
    for ev in db.scalars(consulta):
        datos = evento_a_dict(ev, hoy)
        if not datos['en_retiro']:
            continue
        actual = por_animal.get(ev.animal_id)
        if actual is None or datos['fin_retiro'] > actual['fin_retiro']:
            por_animal[ev.animal_id] = datos
    return sorted(por_animal.values(), key=lambda d: d['fin_retiro'])
