"""Logica de alimentacion: catalogo de ingredientes (ALI-01), formulas por
etapa (ALI-02) y simulador de sustitucion de ingredientes (ALI-03).

Reglas:
- El % de proteina de cada ingrediente es fijo (catalogo global).
- El precio por kg lo edita cada productor para su rancho.
- % proteina de una formula = suma(% inclusion x % proteina del ingrediente) / 100.
- Costo por kg de una formula = suma(% inclusion x precio por kg) / 100.
"""
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.formula import ETAPAS_ALIMENTICIAS, Formula, FormulaIngrediente
from app.models.ingrediente import Ingrediente, PrecioIngrediente

# Catalogo inicial. % de proteina cruda tal como se ofrece: valores de referencia
# de tablas de nutricion ovina; la migracion los siembra con los mismos UUID.
INGREDIENTES_BASE = [
    # nombre, % proteina, tipo
    ('Maíz amarillo grano', 9.0, 'grano'),
    ('Sorgo grano', 10.0, 'grano'),
    ('Cebada grano', 11.5, 'grano'),
    ('Trigo grano', 13.0, 'grano'),
    ('Avena grano', 11.5, 'grano'),
    ('Heno de alfalfa', 17.0, 'forraje'),
    ('Heno de avena', 8.5, 'forraje'),
    ('Rastrojo de maíz', 4.5, 'forraje'),
    ('Paja de trigo', 3.5, 'forraje'),
    ('Heno de zacate', 8.0, 'forraje'),
    ('Pasta de soya', 46.0, 'proteico'),
    ('Pasta de canola', 36.0, 'proteico'),
    ('Harinolina', 41.0, 'proteico'),
    ('Granos secos de destilería (DDGS)', 27.0, 'proteico'),
    ('Salvado de trigo', 15.5, 'subproducto'),
    ('Cascarilla de soya', 11.0, 'subproducto'),
    ('Melaza de caña', 3.0, 'subproducto'),
    ('Premezcla mineral', 0.0, 'mineral'),
]

# Formulas de referencia por etapa (ALI-02). Porcentajes de inclusion que suman 100.
FORMULAS_BASE = {
    'lactancia': {
        'nombre': 'Ovejas en lactancia',
        'descripcion': 'Ovejas paridas hasta el destete. Alta energia y proteina para producir leche.',
        'proteina_objetivo': 16.0,
        'composicion': {
            'Maíz amarillo grano': 35, 'Heno de alfalfa': 30, 'Pasta de soya': 14,
            'Salvado de trigo': 10, 'Melaza de caña': 8, 'Premezcla mineral': 3,
        },
    },
    'crecimiento': {
        'nombre': 'Corderos en crecimiento',
        'descripcion': 'Corderos recien destetados. La etapa que mas proteina necesita.',
        'proteina_objetivo': 18.0,
        'composicion': {
            'Maíz amarillo grano': 40, 'Pasta de soya': 22, 'Heno de alfalfa': 20,
            'Salvado de trigo': 10, 'Melaza de caña': 5, 'Premezcla mineral': 3,
        },
    },
    'desarrollo': {
        'nombre': 'Desarrollo y reemplazos',
        'descripcion': 'Corderas de reemplazo y animales en desarrollo hasta el primer empadre.',
        'proteina_objetivo': 15.0,
        'composicion': {
            'Maíz amarillo grano': 38, 'Heno de alfalfa': 15, 'Rastrojo de maíz': 15,
            'Pasta de soya': 14, 'Salvado de trigo': 10, 'Melaza de caña': 5,
            'Premezcla mineral': 3,
        },
    },
    'engorda': {
        'nombre': 'Corderos en engorda',
        'descripcion': 'Corderos para venta, del destete al peso final. Alta en grano.',
        'proteina_objetivo': 14.0,
        'composicion': {
            'Maíz amarillo grano': 53, 'Pasta de soya': 15, 'Sorgo grano': 10,
            'Rastrojo de maíz': 10, 'Melaza de caña': 7, 'Premezcla mineral': 3,
            'Salvado de trigo': 2,
        },
    },
    'mantenimiento': {
        'nombre': 'Mantenimiento',
        'descripcion': 'Ovejas vacias o recien destetadas y sementales en reposo.',
        'proteina_objetivo': 10.0,
        'composicion': {
            'Rastrojo de maíz': 38, 'Heno de alfalfa': 30, 'Maíz amarillo grano': 20,
            'Salvado de trigo': 5, 'Melaza de caña': 3, 'Pasta de soya': 2,
            'Premezcla mineral': 2,
        },
    },
}

TOLERANCIA_PROTEINA = Decimal('1.0')  # puntos de % de diferencia contra el objetivo
CIEN = Decimal('100')


class ErrorAlimentacion(ValueError):
    """Dato invalido en catalogo, formula o simulacion."""


def uuid_ingrediente(nombre: str) -> uuid.UUID:
    """UUID estable del ingrediente (igual al que siembra la migracion)."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/ingredientes/{nombre}')


def _dec(valor) -> Decimal:
    """Convierte numeros (float, int, str, Decimal) a Decimal sin errores de float."""
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def _redondear(valor: Decimal, decimales: int = 2) -> float:
    """Redondea a `decimales` y devuelve float para la salida JSON/HTML."""
    return float(valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP))


# --- ALI-01 Catalogo de granos y forrajes ---


def sembrar_ingredientes(db: Session) -> int:
    """Inserta los ingredientes base que falten (idempotente). Devuelve cuantos creo."""
    existentes = set(db.scalars(select(Ingrediente.nombre)))
    nuevos = 0
    for nombre, proteina, tipo in INGREDIENTES_BASE:
        if nombre not in existentes:
            db.add(Ingrediente(
                ingrediente_id=uuid_ingrediente(nombre), nombre=nombre,
                proteina_pct=_dec(proteina), tipo=tipo))
            nuevos += 1
    db.flush()
    return nuevos


def precios_del_rancho(db: Session, rancho_id: uuid.UUID) -> dict[uuid.UUID, Decimal]:
    """Mapa ingrediente_id -> precio por kg capturado por el rancho."""
    filas = db.scalars(select(PrecioIngrediente).where(PrecioIngrediente.rancho_id == rancho_id))
    return {p.ingrediente_id: _dec(p.precio_kg) for p in filas}


def listar_catalogo(db: Session, rancho_id: uuid.UUID, tipo: str | None = None) -> list[dict]:
    """Catalogo con el % de proteina fijo y el precio por kg del rancho (o None)."""
    consulta = select(Ingrediente).order_by(Ingrediente.tipo, Ingrediente.nombre)
    if tipo:
        consulta = consulta.where(Ingrediente.tipo == tipo)
    precios = precios_del_rancho(db, rancho_id)
    return [
        {
            'ingrediente_id': ing.ingrediente_id,
            'nombre': ing.nombre,
            'tipo': ing.tipo,
            'proteina_pct': _redondear(_dec(ing.proteina_pct)),
            'precio_kg': _redondear(precios[ing.ingrediente_id]) if ing.ingrediente_id in precios else None,
        }
        for ing in db.scalars(consulta)
    ]


def fijar_precio(db: Session, rancho_id: uuid.UUID, ingrediente_id: uuid.UUID, precio_kg) -> PrecioIngrediente:
    """Crea o actualiza el precio por kg de un ingrediente para el rancho."""
    if db.get(Ingrediente, ingrediente_id) is None:
        raise ErrorAlimentacion('El ingrediente no existe en el catalogo.')
    try:
        precio = _dec(precio_kg)
    except Exception as exc:
        raise ErrorAlimentacion('Escribe el precio con numeros, ej. 6.50') from exc
    if not precio.is_finite() or precio < 0 or precio > Decimal('100000'):
        raise ErrorAlimentacion('El precio por kg debe estar entre 0 y 100,000.')
    registro = db.scalars(select(PrecioIngrediente).where(
        PrecioIngrediente.rancho_id == rancho_id,
        PrecioIngrediente.ingrediente_id == ingrediente_id,
    )).first()
    if registro is None:
        registro = PrecioIngrediente(rancho_id=rancho_id, ingrediente_id=ingrediente_id)
        db.add(registro)
    registro.precio_kg = precio.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    db.commit()
    db.refresh(registro)
    return registro


# --- Calculo de una composicion (comun a ALI-02 y ALI-03) ---


@dataclass
class Linea:
    """Un ingrediente con su % de inclusion dentro de una composicion."""

    ingrediente: Ingrediente
    porcentaje: Decimal


def calcular_composicion(lineas: list[Linea], precios: dict[uuid.UUID, Decimal]) -> dict:
    """Calcula % de proteina, costo por kg y suma de porcentajes de una composicion."""
    suma = sum((l.porcentaje for l in lineas), Decimal(0))
    proteina = sum((l.porcentaje * _dec(l.ingrediente.proteina_pct) for l in lineas), Decimal(0)) / CIEN
    sin_precio = [l.ingrediente.nombre for l in lineas if l.ingrediente.ingrediente_id not in precios]
    costo = None
    if not sin_precio:
        costo = sum((l.porcentaje * precios[l.ingrediente.ingrediente_id] for l in lineas), Decimal(0)) / CIEN
    detalle = []
    for l in lineas:
        precio = precios.get(l.ingrediente.ingrediente_id)
        detalle.append({
            'ingrediente_id': l.ingrediente.ingrediente_id,
            'nombre': l.ingrediente.nombre,
            'porcentaje': _redondear(l.porcentaje),
            'kg_por_100kg': _redondear(l.porcentaje),
            'proteina_pct': _redondear(_dec(l.ingrediente.proteina_pct)),
            'aporte_proteina': _redondear(l.porcentaje * _dec(l.ingrediente.proteina_pct) / CIEN),
            'precio_kg': _redondear(precio) if precio is not None else None,
        })
    return {
        'suma_porcentajes': _redondear(suma),
        'proteina_pct': _redondear(proteina),
        'costo_kg': _redondear(costo, 2) if costo is not None else None,
        'ingredientes_sin_precio': sin_precio,
        'ingredientes': detalle,
        '_proteina': proteina,
        '_costo': costo,
    }


def _limpiar(resultado: dict) -> dict:
    """Quita las llaves internas (Decimal sin redondear) antes de responder."""
    return {k: v for k, v in resultado.items() if not k.startswith('_')}


# --- ALI-02 Formulas para las 5 etapas ---


def asegurar_formulas_base(db: Session, rancho_id: uuid.UUID) -> list[Formula]:
    """Crea, si faltan, las 5 formulas de referencia del rancho (idempotente)."""
    sembrar_ingredientes(db)
    existentes = {f.etapa for f in db.scalars(select(Formula).where(
        Formula.rancho_id == rancho_id, Formula.etapa.is_not(None)))}
    for etapa in ETAPAS_ALIMENTICIAS:
        if etapa in existentes:
            continue
        base = FORMULAS_BASE[etapa]
        formula = Formula(
            rancho_id=rancho_id, etapa=etapa, nombre=base['nombre'],
            descripcion=base['descripcion'], proteina_objetivo_pct=_dec(base['proteina_objetivo']))
        for nombre, pct in base['composicion'].items():
            formula.ingredientes.append(FormulaIngrediente(
                rancho_id=rancho_id, ingrediente_id=uuid_ingrediente(nombre), porcentaje=_dec(pct)))
        db.add(formula)
    db.commit()
    return listar_formulas(db, rancho_id)


def listar_formulas(db: Session, rancho_id: uuid.UUID) -> list[Formula]:
    """Formulas del rancho en el orden de las etapas."""
    formulas = list(db.scalars(select(Formula).where(Formula.rancho_id == rancho_id)))
    orden = {e: i for i, e in enumerate(ETAPAS_ALIMENTICIAS)}
    return sorted(formulas, key=lambda f: (orden.get(f.etapa, 99), f.nombre))


def lineas_de_formula(formula: Formula) -> list[Linea]:
    """Composicion guardada de una formula como lista de Linea."""
    return [Linea(fi.ingrediente, _dec(fi.porcentaje)) for fi in formula.ingredientes]


def evaluar_objetivo(proteina: Decimal, objetivo) -> dict:
    """Compara la proteina contra el objetivo de la etapa."""
    if objetivo is None:
        return {'proteina_objetivo_pct': None, 'diferencia_objetivo': None, 'cumple_objetivo': None}
    diferencia = proteina - _dec(objetivo)
    return {
        'proteina_objetivo_pct': _redondear(_dec(objetivo)),
        'diferencia_objetivo': _redondear(diferencia),
        'cumple_objetivo': abs(diferencia) <= TOLERANCIA_PROTEINA,
    }


def resumen_formula(db: Session, formula: Formula) -> dict:
    """Formula con su % de proteina, costo por kg y comparacion contra el objetivo."""
    calculo = calcular_composicion(lineas_de_formula(formula), precios_del_rancho(db, formula.rancho_id))
    return {
        'formula_id': formula.formula_id,
        'rancho_id': formula.rancho_id,
        'nombre': formula.nombre,
        'descripcion': formula.descripcion,
        'etapa': formula.etapa,
        **_limpiar(calculo),
        **evaluar_objetivo(calculo['_proteina'], formula.proteina_objetivo_pct),
    }


def _lineas_desde_entrada(db: Session, entrada: list[tuple[uuid.UUID, object]]) -> list[Linea]:
    """Valida pares (ingrediente_id, porcentaje) y los convierte en lineas."""
    lineas, vistos = [], set()
    for ingrediente_id, porcentaje in entrada:
        ingrediente = db.get(Ingrediente, ingrediente_id)
        if ingrediente is None:
            raise ErrorAlimentacion('Uno de los ingredientes no existe en el catalogo.')
        if ingrediente_id in vistos:
            raise ErrorAlimentacion(f'{ingrediente.nombre} aparece dos veces.')
        pct = _dec(porcentaje)
        if pct <= 0 or pct > CIEN:
            raise ErrorAlimentacion(f'El % de {ingrediente.nombre} debe ser mayor a 0 y hasta 100.')
        vistos.add(ingrediente_id)
        lineas.append(Linea(ingrediente, pct))
    if not lineas:
        raise ErrorAlimentacion('La formula necesita al menos un ingrediente.')
    suma = sum((l.porcentaje for l in lineas), Decimal(0))
    if abs(suma - CIEN) > Decimal('0.01'):
        raise ErrorAlimentacion(f'Los porcentajes deben sumar 100 (suman {_redondear(suma)}).')
    return lineas


def guardar_composicion(db: Session, formula: Formula, entrada: list[tuple[uuid.UUID, object]]) -> Formula:
    """Reemplaza la composicion de la formula. Los % deben sumar 100."""
    lineas = _lineas_desde_entrada(db, entrada)
    formula.ingredientes.clear()
    db.flush()
    for linea in lineas:
        formula.ingredientes.append(FormulaIngrediente(
            rancho_id=formula.rancho_id, ingrediente_id=linea.ingrediente.ingrediente_id,
            porcentaje=linea.porcentaje.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)))
    db.commit()
    db.refresh(formula)
    return formula


# --- ALI-03 Simulador de sustitucion ---


def simular_sustitucion(
    db: Session,
    formula: Formula,
    ingrediente_sale_id: uuid.UUID,
    ingrediente_entra_id: uuid.UUID,
    porcentaje_sustituido=100,
) -> dict:
    """Simula cambiar un ingrediente por otro (todo o una parte) sin guardar.

    `porcentaje_sustituido` es que parte del ingrediente que sale se reemplaza
    (100 = todo). Devuelve proteina y costo por kg antes y despues.
    """
    actuales = lineas_de_formula(formula)
    sale = next((l for l in actuales if l.ingrediente.ingrediente_id == ingrediente_sale_id), None)
    if sale is None:
        raise ErrorAlimentacion('El ingrediente a sustituir no esta en la formula.')
    entra_ing = db.get(Ingrediente, ingrediente_entra_id)
    if entra_ing is None:
        raise ErrorAlimentacion('El ingrediente nuevo no existe en el catalogo.')
    if ingrediente_entra_id == ingrediente_sale_id:
        raise ErrorAlimentacion('Elige un ingrediente distinto al que quieres sustituir.')
    parte = _dec(porcentaje_sustituido)
    if parte <= 0 or parte > CIEN:
        raise ErrorAlimentacion('La parte a sustituir debe ser mayor a 0 y hasta 100 %.')

    movido = sale.porcentaje * parte / CIEN
    nuevas: list[Linea] = []
    for l in actuales:
        pct = l.porcentaje - movido if l is sale else l.porcentaje
        if l.ingrediente.ingrediente_id == ingrediente_entra_id:
            pct += movido
        if pct > 0:
            nuevas.append(Linea(l.ingrediente, pct))
    if not any(l.ingrediente.ingrediente_id == ingrediente_entra_id for l in nuevas):
        nuevas.append(Linea(entra_ing, movido))

    precios = precios_del_rancho(db, formula.rancho_id)
    antes = calcular_composicion(actuales, precios)
    despues = calcular_composicion(nuevas, precios)
    dif_proteina = despues['_proteina'] - antes['_proteina']
    dif_costo = None
    if antes['_costo'] is not None and despues['_costo'] is not None:
        dif_costo = despues['_costo'] - antes['_costo']
    objetivo = evaluar_objetivo(despues['_proteina'], formula.proteina_objetivo_pct)
    return {
        'formula_id': formula.formula_id,
        'ingrediente_sale': sale.ingrediente.nombre,
        'ingrediente_entra': entra_ing.nombre,
        'porcentaje_sustituido': _redondear(parte),
        'kg_sustituidos_por_100kg': _redondear(movido),
        'antes': _limpiar(antes),
        'despues': _limpiar(despues),
        'diferencia_proteina': _redondear(dif_proteina),
        'diferencia_costo_kg': _redondear(dif_costo) if dif_costo is not None else None,
        **objetivo,
        'mensaje': _mensaje_simulacion(dif_proteina, dif_costo, objetivo['cumple_objetivo']),
    }


def _mensaje_simulacion(dif_proteina: Decimal, dif_costo: Decimal | None, cumple: bool | None) -> str:
    """Resumen en lenguaje sencillo del resultado de la simulacion."""
    partes = []
    if dif_costo is None:
        partes.append('Captura el precio de todos los ingredientes para comparar el costo.')
    elif dif_costo < 0:
        partes.append(f'Ahorras ${_redondear(-dif_costo)} por kg de alimento.')
    elif dif_costo > 0:
        partes.append(f'Cuesta ${_redondear(dif_costo)} mas por kg de alimento.')
    else:
        partes.append('El costo por kg no cambia.')
    if dif_proteina != 0:
        verbo = 'sube' if dif_proteina > 0 else 'baja'
        partes.append(f'La proteina {verbo} {_redondear(abs(dif_proteina))} puntos.')
    if cumple is False:
        partes.append('Ojo: la proteina queda fuera del objetivo de la etapa.')
    return ' '.join(partes)


def aplicar_simulacion(db: Session, formula: Formula, simulacion: dict) -> Formula:
    """Guarda en la formula la composicion resultante de una simulacion."""
    entrada = [(d['ingrediente_id'], d['porcentaje']) for d in simulacion['despues']['ingredientes']]
    # El redondeo a 2 decimales puede dejar la suma en 99.99/100.01: se ajusta
    # la diferencia en el ingrediente de mayor inclusion.
    suma = sum((_dec(p) for _, p in entrada), Decimal(0))
    if suma != CIEN:
        i = max(range(len(entrada)), key=lambda k: _dec(entrada[k][1]))
        entrada[i] = (entrada[i][0], _dec(entrada[i][1]) + (CIEN - suma))
    return guardar_composicion(db, formula, entrada)


# --- Dieta de un animal (usado por DES-01) ---


def etapa_alimenticia(animal: Animal, hoy: date, dias_destete: int = 75) -> str:
    """Etapa de alimentacion del animal, que define su dieta (formula).

    - El estado reproductivo manda: lactancia -> lactancia; mantenimiento -> mantenimiento.
    - Si `animal.etapa` ya es una etapa alimenticia, se respeta.
    - Por edad: hasta el destete y 4 meses -> crecimiento; hasta 9 meses -> desarrollo.
    - Adultos -> mantenimiento.
    """
    if animal.estado_reproductivo in ('lactancia', 'mantenimiento'):
        return animal.estado_reproductivo
    if animal.etapa in ETAPAS_ALIMENTICIAS:
        return animal.etapa
    if animal.fecha_nacimiento is not None:
        edad = (hoy - animal.fecha_nacimiento).days
        if edad <= max(120, dias_destete):
            return 'crecimiento'
        if edad <= 270:
            return 'desarrollo'
    return 'mantenimiento'


def dieta_de_animal(db: Session, animal: Animal, hoy: date) -> Formula | None:
    """Formula del rancho que le toca al animal segun su etapa alimenticia."""
    dias = animal.rancho.dias_destete if animal.rancho is not None else 75
    etapa = etapa_alimenticia(animal, hoy, dias)
    return db.scalars(select(Formula).where(
        Formula.rancho_id == animal.rancho_id, Formula.etapa == etapa)).first()
