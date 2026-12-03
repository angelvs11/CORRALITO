"""Logica de destete (DES-01).

- Fecha programada de destete = fecha de parto + dias_destete del rancho (75 por defecto).
- Alerta: partos sin destete cuya fecha programada ya llego o llega en los
  proximos `dias_aviso` dias.
- Al confirmar el destete la madre pasa de Lactancia a Mantenimiento y con eso
  cambia su dieta (formula de la etapa mantenimiento).
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.nacimiento import Nacimiento
from app.models.rancho import Rancho
from app.services.alimentacion import dieta_de_animal

DIAS_AVISO = 7


class ErrorDestete(ValueError):
    """El destete no se puede confirmar con los datos recibidos."""


def fecha_destete_programada(nacimiento: Nacimiento, dias_destete: int) -> date:
    """Fecha de parto + dias de destete configurados en el rancho."""
    return nacimiento.fecha_parto + timedelta(days=dias_destete)


def _estado_alerta(dias_restantes: int) -> str:
    """vencido (ya paso), hoy, o proximo."""
    if dias_restantes < 0:
        return 'vencido'
    if dias_restantes == 0:
        return 'hoy'
    return 'proximo'


def alertas_destete(db: Session, rancho: Rancho, hoy: date, dias_aviso: int = DIAS_AVISO) -> list[dict]:
    """Partos pendientes de destete que ya toca o tocara en `dias_aviso` dias.

    Ordenadas de la mas atrasada a la mas lejana.
    """
    limite_parto = hoy + timedelta(days=dias_aviso) - timedelta(days=rancho.dias_destete)
    consulta = (
        select(Nacimiento)
        .join(Animal, Animal.animal_id == Nacimiento.madre_id)
        .where(
            Nacimiento.rancho_id == rancho.rancho_id,
            Nacimiento.fecha_destete.is_(None),
            Nacimiento.fecha_parto <= limite_parto,
            Animal.estado == 'activo',
        )
        .order_by(Nacimiento.fecha_parto)
    )
    alertas = []
    for nac in db.scalars(consulta):
        programada = fecha_destete_programada(nac, rancho.dias_destete)
        dias_restantes = (programada - hoy).days
        alertas.append({
            'nacimiento_id': nac.nacimiento_id,
            'madre_id': nac.madre_id,
            'madre_folio': nac.madre.folio,
            'madre_arete': nac.madre.arete,
            'fecha_parto': nac.fecha_parto,
            'crias_vivas': nac.crias_vivas if nac.crias_vivas is not None else nac.crias_nacidas,
            'dias_de_edad': (hoy - nac.fecha_parto).days,
            'fecha_destete_programada': programada,
            'dias_restantes': dias_restantes,
            'estado_alerta': _estado_alerta(dias_restantes),
        })
    return alertas


def confirmar_destete(db: Session, nacimiento: Nacimiento, fecha: date, hoy: date) -> dict:
    """Registra el destete y pasa a la madre de Lactancia a Mantenimiento.

    Devuelve el cambio de estado y de dieta de la madre.
    """
    if nacimiento.fecha_destete is not None:
        raise ErrorDestete(f'Este parto ya se desteto el {nacimiento.fecha_destete.isoformat()}.')
    if fecha <= nacimiento.fecha_parto:
        raise ErrorDestete('La fecha de destete debe ser posterior a la fecha de parto.')
    if fecha > hoy:
        raise ErrorDestete('No se puede confirmar un destete con fecha futura.')

    madre = nacimiento.madre
    estado_anterior = madre.estado_reproductivo
    dieta_anterior = dieta_de_animal(db, madre, hoy)

    nacimiento.fecha_destete = fecha
    madre_cambio = estado_anterior in (None, 'lactancia')
    if madre_cambio:
        madre.estado_reproductivo = 'mantenimiento'
    db.flush()
    dieta_nueva = dieta_de_animal(db, madre, hoy)
    db.commit()

    return {
        'nacimiento_id': nacimiento.nacimiento_id,
        'fecha_destete': fecha,
        'madre_id': madre.animal_id,
        'madre_folio': madre.folio,
        'estado_reproductivo_anterior': estado_anterior,
        'estado_reproductivo_nuevo': madre.estado_reproductivo,
        'madre_cambio_estado': madre_cambio,
        'dieta_anterior': dieta_anterior.nombre if dieta_anterior else None,
        'dieta_nueva': dieta_nueva.nombre if dieta_nueva else None,
    }
