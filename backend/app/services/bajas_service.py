"""Bajas sin borrado fisico y % de mortalidad al nacimiento (tarjeta IND-03, RF-17).

Reglas:

- Una baja es una muerte, una venta o un desecho (rastro), con fecha y causa.
- El animal NUNCA se borra: cambia ``estado`` (muerto, vendido, desecho) y se llenan
  ``fecha_baja`` y ``motivo_baja_id``. Ademas se guarda un registro en ``bajas``.
- Un animal dado de baja sale del inventario activo, pero sigue en su ficha
  (historial) y en la ficha de su madre, para evaluarla.

% de mortalidad al nacimiento (meta 2-3 %, alerta arriba de 3 %):

    crias muertas = crias nacidas muertas (crias_nacidas - crias_vivas del parto)
                  + crias dadas de baja por muerte antes del destete
    % mortalidad  = crias muertas / crias nacidas

La division y la alerta se reutilizan de ``services/indicadores.py`` (IND-01).
"""
import uuid
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.baja import Baja
from app.models.motivo_baja import MotivoBaja
from app.models.nacimiento import Nacimiento
from app.models.rancho import Rancho
from app.services.indicadores import (
    META_MORTALIDAD,
    a_porcentaje,
    mortalidad_en_alerta,
    porcentaje_mortalidad_predestete,
)

TIPOS_BAJA = ('muerto', 'vendido', 'desecho')
ETIQUETAS_TIPO = {'muerto': 'Muerte', 'vendido': 'Venta', 'desecho': 'Desecho (rastro)'}
# Mismos valores (y mismos UUID uuid5) que siembra la migracion inicial
MOTIVOS_BAJA_INICIALES = ('Venta', 'Muerte natural', 'Enfermedad', 'Accidente',
                          'Desecho por bajo desempeño', 'Desecho por edad', 'Otro')
DIAS_PERIODO_MORTALIDAD = 365  # la alerta mira los partos del ultimo anio


class ErrorBaja(ValueError):
    """Error de validacion al registrar una baja."""


def _uuid_motivo_determinista(nombre: str) -> uuid.UUID:
    """UUID fijo por nombre, igual al de la migracion inicial."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/motivos_baja/{nombre}')


def asegurar_catalogo_motivos(db: Session) -> list[MotivoBaja]:
    """Garantiza los motivos de baja iniciales (por si la BD no corrio la migracion)."""
    existentes = {m.nombre for m in db.query(MotivoBaja).all()}
    faltantes = [n for n in MOTIVOS_BAJA_INICIALES if n not in existentes]
    for nombre in faltantes:
        db.add(MotivoBaja(motivo_baja_id=_uuid_motivo_determinista(nombre), nombre=nombre))
    if faltantes:
        db.commit()
    orden = {n: i for i, n in enumerate(MOTIVOS_BAJA_INICIALES)}
    motivos = db.query(MotivoBaja).all()
    motivos.sort(key=lambda m: (orden.get(m.nombre, 999), m.nombre))
    return motivos


def _validar_baja(
    db: Session, animal: Animal, tipo: str, fecha: date | None, motivo_baja_id: uuid.UUID | None,
) -> str:
    """Revisa las reglas de negocio de la baja y regresa el tipo limpio."""
    if animal.estado != 'activo':
        raise ErrorBaja(f'El animal Folio {animal.folio} ya fue dado de baja ({animal.estado}).')
    tipo_limpio = (tipo or '').strip().lower()
    if tipo_limpio not in TIPOS_BAJA:
        raise ErrorBaja('El tipo de baja debe ser muerte, venta o desecho.')
    if fecha is None:
        raise ErrorBaja('La fecha de la baja es obligatoria.')
    if fecha > date.today():
        raise ErrorBaja('La fecha de la baja no puede ser futura.')
    if animal.fecha_nacimiento is not None and fecha < animal.fecha_nacimiento:
        raise ErrorBaja('La fecha de la baja no puede ser anterior al nacimiento del animal.')
    if motivo_baja_id is None:
        raise ErrorBaja('Elige la causa de la baja.')
    if db.query(MotivoBaja).filter(MotivoBaja.motivo_baja_id == motivo_baja_id).first() is None:
        raise ErrorBaja('La causa seleccionada no existe en el catalogo.')
    return tipo_limpio


def registrar_baja(
    db: Session,
    rancho_id: uuid.UUID,
    animal_id: uuid.UUID,
    tipo: str,
    fecha: date | None,
    motivo_baja_id: uuid.UUID | None,
    detalle: str | None = None,
    precio: float | None = None,
    comprador: str | None = None,
    usuario_id: uuid.UUID | None = None,
) -> Baja:
    """Da de baja un animal del rancho sin borrarlo y guarda el registro en ``bajas``."""
    animal = db.query(Animal).filter(
        Animal.animal_id == animal_id, Animal.rancho_id == rancho_id).first()
    if animal is None:
        raise ErrorBaja('No se encontro el animal en este rancho.')
    tipo_limpio = _validar_baja(db, animal, tipo, fecha, motivo_baja_id)
    if precio is not None and precio < 0:
        raise ErrorBaja('El precio no puede ser negativo.')

    es_venta = tipo_limpio == 'vendido'
    baja = Baja(
        rancho_id=rancho_id,
        animal_id=animal.animal_id,
        motivo_baja_id=motivo_baja_id,
        fecha=fecha,
        tipo=tipo_limpio,
        detalle=(detalle or '').strip() or None,
        precio=precio if es_venta else None,
        comprador=((comprador or '').strip() or None) if es_venta else None,
        registrado_por=usuario_id,
    )
    animal.estado = tipo_limpio
    animal.fecha_baja = fecha
    animal.motivo_baja_id = motivo_baja_id
    db.add(baja)
    db.commit()
    db.refresh(baja)
    return baja


def listar_bajas(
    db: Session,
    rancho_id: uuid.UUID,
    tipo: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[dict]:
    """Lista las bajas del rancho (mas recientes primero) con filtro por tipo y fechas."""
    consulta = _consulta_bajas(db).filter(Baja.rancho_id == rancho_id)
    tipo_limpio = (tipo or '').strip().lower()
    if tipo_limpio in TIPOS_BAJA:
        consulta = consulta.filter(Baja.tipo == tipo_limpio)
    if desde is not None:
        consulta = consulta.filter(Baja.fecha >= desde)
    if hasta is not None:
        consulta = consulta.filter(Baja.fecha <= hasta)
    filas = consulta.order_by(Baja.fecha.desc(), Baja.creado_en.desc()).all()
    return [_baja_a_dict(baja, animal, motivo) for baja, animal, motivo in filas]


def _consulta_bajas(db: Session):
    """Consulta base: cada baja con su animal y su causa (motivo)."""
    return db.query(Baja, Animal, MotivoBaja).join(
        Animal, Baja.animal_id == Animal.animal_id).outerjoin(
        MotivoBaja, Baja.motivo_baja_id == MotivoBaja.motivo_baja_id)


def _baja_a_dict(baja: Baja, animal: Animal, motivo: MotivoBaja | None) -> dict:
    """Arma el diccionario de salida de una baja con datos del animal."""
    return {
        'baja_id': baja.baja_id,
        'animal_id': animal.animal_id,
        'folio': animal.folio,
        'arete': animal.arete,
        'sexo': animal.sexo,
        'madre_id': animal.madre_id,
        'tipo': baja.tipo,
        'tipo_etiqueta': ETIQUETAS_TIPO.get(baja.tipo, baja.tipo),
        'fecha': baja.fecha,
        'motivo_baja_id': baja.motivo_baja_id,
        'causa': motivo.nombre if motivo is not None else None,
        'detalle': baja.detalle,
        'precio': float(baja.precio) if baja.precio is not None else None,
        'comprador': baja.comprador,
    }


def historial_bajas_animal(db: Session, rancho_id: uuid.UUID, animal_id: uuid.UUID) -> list[dict]:
    """Bajas registradas de un animal (para su ficha / historial)."""
    filas = _consulta_bajas(db).filter(
        Baja.rancho_id == rancho_id, Baja.animal_id == animal_id).order_by(Baja.fecha.desc()).all()
    return [_baja_a_dict(baja, animal, motivo) for baja, animal, motivo in filas]


def _murio_antes_del_destete(cria: Animal, dias_destete: int) -> bool:
    """True si la cria murio entre su nacimiento y el destete."""
    if cria.estado != 'muerto' or cria.fecha_baja is None or cria.fecha_nacimiento is None:
        return False
    return cria.fecha_baja <= cria.fecha_nacimiento + timedelta(days=dias_destete)


def crias_de_madre(db: Session, rancho_id: uuid.UUID, madre_id: uuid.UUID, dias_destete: int = 75) -> dict:
    """Crias de una madre (activas y dadas de baja) y su % de mortalidad, para evaluarla."""
    crias = db.query(Animal).filter(
        Animal.rancho_id == rancho_id, Animal.madre_id == madre_id,
    ).order_by(Animal.fecha_nacimiento.desc(), Animal.folio.asc()).all()
    partos = db.query(Nacimiento).filter(
        Nacimiento.rancho_id == rancho_id, Nacimiento.madre_id == madre_id).all()

    nacidas_en_partos = sum(p.crias_nacidas or 0 for p in partos)
    nacidas_muertas = sum(_nacidas_muertas(p) for p in partos)
    muertas_predestete = sum(1 for c in crias if _murio_antes_del_destete(c, dias_destete))
    nacidas = max(nacidas_en_partos, len(crias) + nacidas_muertas)
    muertas = nacidas_muertas + muertas_predestete
    mortalidad = porcentaje_mortalidad_predestete(muertas, nacidas) if nacidas else None

    return {
        'crias': [_cria_a_dict(c) for c in crias],
        'crias_nacidas': nacidas,
        'crias_muertas': muertas,
        'porcentaje_mortalidad': a_porcentaje(mortalidad),
        'alerta': mortalidad_en_alerta(mortalidad),
    }


def _cria_a_dict(cria: Animal) -> dict:
    """Datos minimos de una cria para la ficha de su madre."""
    return {
        'animal_id': cria.animal_id,
        'folio': cria.folio,
        'sexo': cria.sexo,
        'fecha_nacimiento': cria.fecha_nacimiento,
        'estado': cria.estado,
        'fecha_baja': cria.fecha_baja,
    }


def _nacidas_muertas(parto: Nacimiento) -> int:
    """Crias que nacieron muertas en un parto (si se capturo crias_vivas)."""
    if parto.crias_vivas is None:
        return 0
    return max((parto.crias_nacidas or 0) - parto.crias_vivas, 0)


def mortalidad_al_nacimiento(
    db: Session,
    rancho: Rancho,
    hoy: date | None = None,
    dias_periodo: int = DIAS_PERIODO_MORTALIDAD,
) -> dict:
    """% de mortalidad de crias (nacimiento a destete) de los partos del ultimo periodo."""
    hoy = hoy or date.today()
    inicio = hoy - timedelta(days=dias_periodo)
    dias_destete = rancho.dias_destete or 75

    partos = db.query(Nacimiento).filter(
        Nacimiento.rancho_id == rancho.rancho_id,
        Nacimiento.fecha_parto >= inicio, Nacimiento.fecha_parto <= hoy).all()
    crias_nacidas = int(sum(p.crias_nacidas or 0 for p in partos))
    nacidas_muertas = sum(_nacidas_muertas(p) for p in partos)

    crias = _crias_nacidas_en_periodo(db, rancho.rancho_id, partos, inicio, hoy)
    muertas_predestete = sum(1 for c in crias if _murio_antes_del_destete(c, dias_destete))
    # Si aun no hay partos capturados, cuentan las crias registradas con madre
    crias_nacidas = max(crias_nacidas, len(crias) + nacidas_muertas)

    crias_muertas = min(nacidas_muertas + muertas_predestete, crias_nacidas)
    mortalidad = porcentaje_mortalidad_predestete(crias_muertas, crias_nacidas)
    return {
        'desde': inicio,
        'hasta': hoy,
        'crias_nacidas': crias_nacidas,
        'crias_muertas': crias_muertas,
        'porcentaje': a_porcentaje(mortalidad),
        'meta_porcentaje': a_porcentaje(META_MORTALIDAD),
        'alerta': mortalidad_en_alerta(mortalidad),
    }


def _crias_nacidas_en_periodo(
    db: Session, rancho_id: uuid.UUID, partos: list[Nacimiento], inicio: date, hoy: date,
) -> list[Animal]:
    """Crias registradas del periodo: ligadas a un parto o nacidas en el rancho con madre."""
    ids_partos = [p.nacimiento_id for p in partos]
    condicion = (Animal.madre_id.isnot(None)) | (Animal.motivo_ingreso == 'nacimiento')
    if ids_partos:
        condicion = condicion | Animal.nacimiento_id.in_(ids_partos)
    return db.query(Animal).filter(
        Animal.rancho_id == rancho_id,
        Animal.fecha_nacimiento >= inicio, Animal.fecha_nacimiento <= hoy,
        condicion).all()


def contar_bajas_por_tipo(db: Session, rancho_id: uuid.UUID) -> dict[str, int]:
    """Cuantas bajas hay de cada tipo en el rancho (para los chips de filtro)."""
    filas = db.query(Baja.tipo, func.count(Baja.baja_id)).filter(
        Baja.rancho_id == rancho_id).group_by(Baja.tipo).all()
    conteo = {tipo: 0 for tipo in TIPOS_BAJA}
    conteo.update({tipo: total for tipo, total in filas})
    return conteo
