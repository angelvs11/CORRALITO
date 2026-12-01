"""Alertas para decidir desecho: vientres improductivos y malas madres (tarjeta IND-04).

Del resumen de la reunion (Modulo 5) y del Excel del Mtro. Melendez:

1. Vientre improductivo: hembra ACTIVA en edad reproductiva que no ha parido ni
   esta gestante en los ultimos 12 meses (ej. tener 1,000 borregas y no ver que
   100 no han parido).

   - Edad reproductiva: la cordera entra al primer empadre a los 270 dias
     (Parametros > Edad1Emp). Solo se juzga a la hembra cuando ya lleva 12 meses
     completos en edad reproductiva (270 + 365 dias de edad); antes de eso aun
     no ha tenido tiempo de parir y no seria justo alertarla.
   - Cuenta como "productiva" si tuvo un parto en los ultimos 12 meses (tabla
     ``nacimientos`` o una cria registrada con ella como madre) o si su estado
     reproductivo es gestante o lactancia.
   - Sin fecha de nacimiento no se puede saber su edad: no se alerta (None).

2. Mala madre: hembra ACTIVA que perdio TODAS sus crias en 2 partos o mas
   (ej. Borrega 80: trillizos muertos y, 6 meses despues, 2 crias muertas).

   - Una cria se cuenta perdida si nacio muerta (crias_nacidas - crias_vivas) o
     si se dio de baja por muerte antes del destete (dias_destete del rancho).
     Ambas reglas se reutilizan de ``bajas_service`` (IND-03).
   - Se revisa TODO el historial de la madre: las crias dadas de baja nunca se
     borran (AGENTS.md), asi que siguen contando para evaluarla.

Las hembras dadas de baja (vendidas, muertas, desecho) nunca se alertan, y nunca
se mezclan ranchos: cada funcion recibe solo los datos de UN rancho.

Igual que en IND-01 e IND-02, la logica (``revisar_para_desecho`` y sus ayudantes)
es pura: recibe objetos con atributos (filas del ORM o ``SimpleNamespace`` en las
pruebas). Solo ``alertas_desecho`` consulta la base de datos.
"""
import uuid
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.nacimiento import Nacimiento
from app.models.rancho import Rancho
# Reglas de crias muertas ya definidas en IND-03 (no se duplican)
from app.services.bajas_service import _murio_antes_del_destete, _nacidas_muertas

EDAD_PRIMER_EMPADRE_DIAS = 270  # Excel, hoja Parametros: Edad1Emp
DIAS_SIN_PARTO = 365  # "ultimos 12 meses" de la tarjeta
PARTOS_PERDIDOS_PARA_DESECHO = 2  # Borrega 80: dos partos con todas las crias muertas
DIAS_DESTETE_DEFAULT = 75
ESTADOS_PRODUCTIVOS = ('gestante', 'lactancia')

IMPRODUCTIVA = 'improductiva'
MALA_MADRE = 'mala_madre'
ETIQUETAS_MOTIVO = {IMPRODUCTIVA: 'Vientre improductivo', MALA_MADRE: 'Mala madre'}


def _limpiar(texto: str | None) -> str:
    """Texto en minusculas, sin espacios ni acentos comunes (para comparar estados)."""
    limpio = (texto or '').strip().lower()
    return limpio.replace('í', 'i').replace('á', 'a')


def es_hembra_activa(animal) -> bool:
    """True si es hembra y sigue en el inventario activo del rancho."""
    return _limpiar(animal.sexo) == 'hembra' and _limpiar(animal.estado) == 'activo'


def edad_en_dias(animal, hoy: date) -> int | None:
    """Edad en dias al dia de hoy. Regresa None si no hay fecha de nacimiento."""
    if animal.fecha_nacimiento is None:
        return None
    return (hoy - animal.fecha_nacimiento).days


def puede_juzgarse_improductiva(animal, hoy: date) -> bool:
    """True si la hembra ya lleva 12 meses completos en edad reproductiva."""
    edad = edad_en_dias(animal, hoy)
    if edad is None:
        return False
    return edad >= EDAD_PRIMER_EMPADRE_DIAS + DIAS_SIN_PARTO


def esta_gestante_o_lactando(animal) -> bool:
    """True si su estado reproductivo indica gestacion o lactancia."""
    return _limpiar(animal.estado_reproductivo) in ESTADOS_PRODUCTIVOS


def fechas_de_parto(madre, partos: list, crias: list) -> list[date]:
    """Fechas de parto de una madre: tabla nacimientos + crias registradas con ella."""
    fechas = {p.fecha_parto for p in partos if p.madre_id == madre.animal_id}
    fechas |= {c.fecha_nacimiento for c in crias
               if c.madre_id == madre.animal_id and c.fecha_nacimiento is not None}
    return sorted(fechas)


def es_vientre_improductivo(madre, partos: list, crias: list, hoy: date) -> bool:
    """Hembra en edad reproductiva sin parto ni gestacion en los ultimos 12 meses."""
    if not es_hembra_activa(madre) or not puede_juzgarse_improductiva(madre, hoy):
        return False
    if esta_gestante_o_lactando(madre):
        return False
    inicio = hoy - timedelta(days=DIAS_SIN_PARTO)
    return not any(inicio <= f <= hoy for f in fechas_de_parto(madre, partos, crias))


def _crias_del_parto(parto, crias_madre: list) -> list:
    """Crias registradas de un parto: ligadas por nacimiento_id o nacidas ese dia."""
    return [c for c in crias_madre if c.nacimiento_id == parto.nacimiento_id
            or (c.nacimiento_id is None and c.fecha_nacimiento == parto.fecha_parto)]


def resultado_partos(madre, partos: list, crias: list, dias_destete: int) -> list[dict]:
    """Por cada parto de la madre: fecha, crias nacidas y crias perdidas."""
    crias_madre = [c for c in crias if c.madre_id == madre.animal_id]
    usadas = set()
    resultados = []
    for parto in sorted((p for p in partos if p.madre_id == madre.animal_id),
                        key=lambda p: p.fecha_parto):
        del_parto = _crias_del_parto(parto, crias_madre)
        usadas |= {id(c) for c in del_parto}
        muertas = _nacidas_muertas(parto) + sum(
            1 for c in del_parto if _murio_antes_del_destete(c, dias_destete))
        nacidas = max(parto.crias_nacidas or 0, len(del_parto))
        resultados.append({'fecha': parto.fecha_parto, 'nacidas': nacidas,
                           'muertas': min(muertas, nacidas)})
    resultados.extend(_partos_sin_registro(
        [c for c in crias_madre if id(c) not in usadas], dias_destete))
    return sorted(resultados, key=lambda r: r['fecha'])


def _partos_sin_registro(crias_sueltas: list, dias_destete: int) -> list[dict]:
    """Agrupa por fecha las crias con madre pero sin parto capturado (antes de NAC-01)."""
    por_fecha = defaultdict(list)
    for cria in crias_sueltas:
        if cria.fecha_nacimiento is not None:
            por_fecha[cria.fecha_nacimiento].append(cria)
    return [{'fecha': fecha, 'nacidas': len(grupo),
             'muertas': sum(1 for c in grupo if _murio_antes_del_destete(c, dias_destete))}
            for fecha, grupo in por_fecha.items()]


def partos_con_crias_perdidas(madre, partos: list, crias: list, dias_destete: int) -> list[dict]:
    """Partos donde murieron TODAS las crias (al nacer o antes del destete)."""
    return [r for r in resultado_partos(madre, partos, crias, dias_destete)
            if r['nacidas'] > 0 and r['muertas'] >= r['nacidas']]


def es_mala_madre(madre, partos: list, crias: list, dias_destete: int) -> bool:
    """Hembra activa que perdio todas sus crias en 2 partos o mas."""
    if not es_hembra_activa(madre):
        return False
    perdidos = partos_con_crias_perdidas(madre, partos, crias, dias_destete)
    return len(perdidos) >= PARTOS_PERDIDOS_PARA_DESECHO


def _motivo_improductiva(madre, partos: list, crias: list) -> str:
    """Texto del motivo de vientre improductivo con la fecha de su ultimo parto."""
    fechas = fechas_de_parto(madre, partos, crias)
    detalle = f'ultimo parto {fechas[-1].isoformat()}' if fechas else 'nunca ha parido'
    return f'Vientre improductivo: sin parto ni gestacion en 12 meses ({detalle})'


def _motivo_mala_madre(perdidos: list[dict]) -> str:
    """Texto del motivo de mala madre con el detalle de cada parto perdido."""
    detalle = '; '.join(f"{r['fecha'].isoformat()}: {r['muertas']} de {r['nacidas']} muertas"
                        for r in perdidos)
    return f'Mala madre: perdio todas sus crias en {len(perdidos)} partos ({detalle})'


def revisar_hembra(madre, partos: list, crias: list, hoy: date, dias_destete: int) -> dict | None:
    """Alerta de desecho de una hembra con sus motivos. None si no hay nada que revisar."""
    tipos, motivos = [], []
    if es_vientre_improductivo(madre, partos, crias, hoy):
        tipos.append(IMPRODUCTIVA)
        motivos.append(_motivo_improductiva(madre, partos, crias))
    if es_mala_madre(madre, partos, crias, dias_destete):
        tipos.append(MALA_MADRE)
        motivos.append(_motivo_mala_madre(
            partos_con_crias_perdidas(madre, partos, crias, dias_destete)))
    if not tipos:
        return None
    edad = edad_en_dias(madre, hoy)
    return {
        'animal_id': madre.animal_id,
        'folio': madre.folio,
        'arete': madre.arete,
        'edad_meses': edad // 30 if edad is not None else None,
        'tipos': tipos,
        'motivos': motivos,
    }


def revisar_para_desecho(
    rancho_id, animales: list, partos: list, hoy: date, dias_destete: int = DIAS_DESTETE_DEFAULT,
) -> list[dict]:
    """Lista "Revisar para desecho" de UN rancho, ordenada por folio.

    ``animales`` puede traer animales de cualquier estado (las crias dadas de baja
    cuentan para evaluar a la madre); solo se alertan hembras activas del rancho.
    """
    del_rancho = [a for a in animales if a.rancho_id == rancho_id]
    partos_rancho = [p for p in partos if p.rancho_id == rancho_id]
    alertas = []
    for animal in del_rancho:
        if es_hembra_activa(animal):
            alerta = revisar_hembra(animal, partos_rancho, del_rancho, hoy, dias_destete)
            if alerta is not None:
                alertas.append(alerta)
    return sorted(alertas, key=lambda a: a['folio'])


def contar_por_tipo(alertas: list[dict]) -> dict:
    """Total de hembras a revisar y cuantas hay de cada motivo (para el contador)."""
    return {
        'total': len(alertas),
        IMPRODUCTIVA: sum(1 for a in alertas if IMPRODUCTIVA in a['tipos']),
        MALA_MADRE: sum(1 for a in alertas if MALA_MADRE in a['tipos']),
    }


def alertas_desecho(db: Session, rancho: Rancho, hoy: date | None = None) -> list[dict]:
    """Lee los animales y partos del rancho en sesion y arma la lista de desecho."""
    hoy = hoy or date.today()
    rancho_id: uuid.UUID = rancho.rancho_id
    animales = db.query(Animal).filter(Animal.rancho_id == rancho_id).all()
    partos = db.query(Nacimiento).filter(Nacimiento.rancho_id == rancho_id).all()
    return revisar_para_desecho(
        rancho_id, animales, partos, hoy, rancho.dias_destete or DIAS_DESTETE_DEFAULT)
