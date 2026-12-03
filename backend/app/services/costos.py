"""Costos de alimentacion, ingresos y utilidad del rancho (tarjeta IND-05, RF-18).

Formulas del Excel "Proyeccion de la produccion ovina" del Mtro. Melendez
(hojas Parametros y Ciclo):

- kg tal como se ofrece (TCO) = kg de materia seca (MS) / % MS de la dieta
- costo de una etapa = animales x dias x kg MS/animal/dia / % MS x precio por kg
  (tabla F de la hoja Ciclo, una fila por etapa del ciclo productivo)
- precio por kg de una formula = promedio de los precios de sus ingredientes,
  pesado por su % de inclusion. El precio lo edita cada productor para SU rancho
  (``precios_ingredientes``); el % de proteina es fijo del catalogo y aqui no se usa.
- ingreso de una venta = kg x precio en pie ($/kg)
- utilidad = ingresos - costos

AVISO: por ahora la app solo captura el costo de alimentacion. Mientras no se
capturen otros costos (medicinas, mano de obra, transporte...), la utilidad
es solo "sobre costo de alimento", igual que la seccion G del Excel.

Igual que en IND-01 a IND-04, la logica es pura (recibe numeros o diccionarios y
regresa numeros), y regresa ``None`` cuando no hay datos para que la pantalla
muestre "Sin datos". Solo las funciones del final consultan la base de datos, y
siempre filtran por el ``rancho_id`` recibido: nunca se mezclan ranchos.
"""
import math
import uuid
from dataclasses import dataclass, replace
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.animal import Animal
from app.models.baja import Baja
from app.models.formula import Formula, FormulaIngrediente
from app.models.ingrediente import PrecioIngrediente
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho

AVISO_SOLO_ALIMENTACION = (
    'La utilidad solo incluye el costo de alimentacion. No se han capturado otros costos '
    '(medicinas, mano de obra, transporte), asi que la ganancia real puede ser menor.')
PREGUNTA_ASESORES = (
    'Pregunta abierta para los asesores: ademas de la alimentacion, que otros costos deben '
    'entrar en la utilidad (medicinas y vacunas, mano de obra, transporte, renta, luz y agua, '
    'compra de sementales)? Tambien: el ingreso por ovejas de desecho al rastro, cuenta?')

DIAS_PERIODO_DEFAULT = 365  # la pantalla mira el ultimo anio si no se elige periodo

# Hoja Parametros del Excel (valores de referencia para ovinos de pelo)
PARAMETROS_EXCEL = {
    'hembras': 10,                    # Hembras
    'hembras_por_semental': 25,       # RelHM
    'dias_empadre': 35,               # DEmp
    'dias_gestacion': 150,            # DGest
    'dias_lactancia': 60,             # DLact (edad al destete)
    'dias_descanso': 30,              # DRecup
    'edad_primer_empadre': 270,       # Edad1Emp
    'prenez': 0.88,                   # PPrenez
    'partos': 0.95,                   # PParto
    'prolificidad': 1.5,              # Prolif
    'proporcion_hembras': 0.5,        # SexoH
    'retencion_corderas': 0.35,       # PRet
    'mortalidad_ovejas_anual': 0.04,  # MOveja
    'mortalidad_predestete': 0.10,    # MPre
    'mortalidad_engorda': 0.03,       # MEng
    'mortalidad_recria': 0.03,        # MRec
    'desecho_anual': 0.20,            # Desecho
    'peso_destete': 17,               # PDest
    'ganancia_engorda': 0.25,         # GDPEng
    'peso_final': 45,                 # PFinal
    'peso_desecho': 42,               # PDesecho
    'precio_cordero_pie': 50,         # PrecioCordero ($/kg en pie)
    'precio_desecho_pie': 30,         # PrecioDesecho ($/kg en pie)
}


@dataclass(frozen=True)
class Categoria:
    """Consumo de una categoria animal (Parametros > Consumo de alimento)."""
    nombre: str
    kg_ms_dia: float      # kg de materia seca por animal por dia
    ms_dieta: float       # % MS de la dieta, como proporcion (0.89 = 89 %)
    precio_kg: float | None  # $ por kg tal como se ofrece


CATEGORIAS_EXCEL = {
    'vacia': Categoria('Oveja vacia', 1.2, 0.90, 1.8),
    'gestante': Categoria('Oveja gestante', 1.4, 0.90, 1.8),
    'lactancia': Categoria('Oveja en lactancia', 2.0, 0.90, 2.8),
    'semental': Categoria('Semental', 1.6, 0.90, 2.0),
    'creep': Categoria('Cordero lactante (creep)', 0.15, 0.89, 8.0),
    'engorda': Categoria('Cordero en engorda', 1.3, 0.89, 6.5),
    'recria': Categoria('Cordera en recria', 1.0, 0.90, 3.0),
}


# --- Formulas basicas ---


def a_proporcion(valor: float | None) -> float | None:
    """Convierte un % a proporcion: 89 -> 0.89 y 0.89 se queda igual."""
    if valor is None:
        return None
    return valor / 100 if valor > 1 else valor


def kg_tal_como_se_ofrece(kg_ms: float, ms_dieta: float) -> float:
    """kg tal como se ofrece = kg de materia seca / % MS de la dieta."""
    ms = a_proporcion(ms_dieta)
    if ms is None or ms <= 0:
        raise ValueError('El % de materia seca de la dieta debe ser mayor que 0')
    if kg_ms < 0:
        raise ValueError('Los kg de materia seca no pueden ser negativos')
    return kg_ms / ms


def costo_etapa(animales: float, dias: float, categoria: Categoria) -> dict:
    """Consumo y costo de una etapa: animales x dias x kg MS/dia, pasado a TCO y a $."""
    if animales < 0 or dias < 0:
        raise ValueError('Animales y dias no pueden ser negativos')
    kg_ms = animales * dias * categoria.kg_ms_dia
    kg_tco = kg_tal_como_se_ofrece(kg_ms, categoria.ms_dieta)
    costo = kg_tco * categoria.precio_kg if categoria.precio_kg is not None else None
    return {'animales': animales, 'dias': dias, 'kg_ms_dia': categoria.kg_ms_dia,
            'kg_ms': kg_ms, 'kg_tco': kg_tco, 'precio_kg': categoria.precio_kg, 'costo': costo}


def precio_kg_formula(composicion: list[tuple[float, float | None]]) -> float | None:
    """Precio por kg de una formula: sum(% inclusion x precio) / sum(% inclusion).

    ``composicion`` es una lista de (porcentaje de inclusion, precio por kg del rancho).
    Regresa None si la formula esta vacia o si a algun ingrediente le falta precio.
    """
    if not composicion or any(precio is None for _, precio in composicion):
        return None
    total_pct = sum(pct for pct, _ in composicion)
    if total_pct <= 0:
        return None
    return sum(pct * precio for pct, precio in composicion) / total_pct


def ingreso_venta(kg: float | None, precio_pie_kg: float | None) -> float | None:
    """Ingreso de una venta = kg x precio en pie ($/kg). None si falta algun dato."""
    if kg is None or precio_pie_kg is None:
        return None
    if kg < 0 or precio_pie_kg < 0:
        raise ValueError('Los kg y el precio no pueden ser negativos')
    return kg * precio_pie_kg


def costo_por_periodo(costo_ciclo: float | None, dias_ciclo: float, dias_periodo: int) -> float | None:
    """Prorratea el costo de un ciclo a un periodo: costo x dias del periodo / dias del ciclo."""
    if costo_ciclo is None or dias_ciclo <= 0:
        return None
    return costo_ciclo * dias_periodo / dias_ciclo


def utilidad(ingresos: float | None, costo_alimentacion: float | None,
             otros_costos: float | None = None) -> dict:
    """Utilidad = ingresos - costos. Si no hay otros costos capturados, regresa el aviso."""
    solo_alimentacion = not otros_costos
    if ingresos is None or costo_alimentacion is None:
        valor = None
    else:
        valor = ingresos - costo_alimentacion - (otros_costos or 0)
    return {
        'ingresos': ingresos,
        'costo_alimentacion': costo_alimentacion,
        'otros_costos': otros_costos or 0,
        'utilidad': valor,
        'solo_alimentacion': solo_alimentacion,
        'aviso': AVISO_SOLO_ALIMENTACION if solo_alimentacion else None,
    }


# --- Hoja Ciclo: flujo de animales (seccion C) y consumo por etapa (seccion F) ---


def tiempos_del_ciclo(p: dict) -> dict:
    """Seccion A de la hoja Ciclo: intervalo entre ciclos y dias de engorda y recria."""
    intervalo = p['dias_empadre'] + p['dias_gestacion'] + p['dias_lactancia'] + p['dias_descanso']
    return {
        'intervalo': intervalo,
        'ciclos_por_anio': 365 / intervalo,
        'dias_engorda': (p['peso_final'] - p['peso_destete']) / p['ganancia_engorda'],
        'dias_recria': p['edad_primer_empadre'] - p['dias_lactancia'],
    }


def flujo_del_ciclo(p: dict) -> dict:
    """Seccion C de la hoja Ciclo: cuantos animales hay en cada paso del ciclo."""
    t = tiempos_del_ciclo(p)
    hembras = p['hembras']
    prenadas = hembras * p['prenez']
    paridas = prenadas * p['partos']
    nacidas = paridas * p['prolificidad']
    destetadas = nacidas * (1 - p['mortalidad_predestete'])
    retenidas = destetadas * p['proporcion_hembras'] * p['retencion_corderas']
    a_engorda = destetadas - retenidas
    return {
        'hembras': hembras,
        'sementales': math.ceil(hembras / p['hembras_por_semental']) if hembras else 0,
        'prenadas': prenadas,
        'vacias': hembras - prenadas,
        'paridas': paridas,
        'nacidas': nacidas,
        'destetadas': destetadas,
        'retenidas': retenidas,
        'a_engorda': a_engorda,
        'finalizados': a_engorda * (1 - p['mortalidad_engorda']),
        'ovejas_muertas': hembras * p['mortalidad_ovejas_anual'] * t['intervalo'] / 365,
        'ovejas_desecho': hembras * p['desecho_anual'] * t['intervalo'] / 365,
    }


def etapas_del_ciclo(p: dict, categorias: dict[str, Categoria] | None = None) -> list[dict]:
    """Tabla F de la hoja Ciclo: consumo y costo de alimento por etapa del ciclo."""
    cat = categorias or CATEGORIAS_EXCEL
    t, f = tiempos_del_ciclo(p), flujo_del_ciclo(p)
    filas = [
        ('empadre', 'Empadre - ovejas', 'vacia', f['hembras'], p['dias_empadre']),
        ('gestacion', 'Gestacion - ovejas prenadas', 'gestante', f['prenadas'], p['dias_gestacion']),
        ('vacias', 'Ovejas vacias (gestacion + lactancia)', 'vacia', f['vacias'],
         p['dias_gestacion'] + p['dias_lactancia']),
        ('lactancia', 'Lactancia - ovejas paridas', 'lactancia', f['paridas'], p['dias_lactancia']),
        ('creep', 'Lactancia - corderos (creep)', 'creep',
         (f['nacidas'] + f['destetadas']) / 2, p['dias_lactancia']),
        ('descanso', 'Descanso post-destete - ovejas', 'vacia',
         f['hembras'] - f['ovejas_muertas'], p['dias_descanso']),
        ('sementales', 'Sementales (todo el ciclo)', 'semental', f['sementales'], t['intervalo']),
        ('engorda', 'Engorda - corderos', 'engorda',
         (f['a_engorda'] + f['finalizados']) / 2, t['dias_engorda']),
        ('recria', 'Recria - corderas de reemplazo', 'recria',
         f['retenidas'] * (1 - p['mortalidad_recria'] / 2), t['dias_recria']),
    ]
    return [{'clave': clave, 'etapa': nombre, 'categoria': c, **costo_etapa(animales, dias, cat[c])}
            for clave, nombre, c, animales, dias in filas]


def total_de_etapas(etapas: list[dict]) -> dict:
    """Fila TOTAL de la tabla F. El costo es None si a alguna etapa le falta precio."""
    costos = [e['costo'] for e in etapas]
    return {
        'kg_ms': sum(e['kg_ms'] for e in etapas),
        'kg_tco': sum(e['kg_tco'] for e in etapas),
        'costo': None if any(c is None for c in costos) else sum(costos),
    }


def resultado_proyectado(p: dict, costo_ciclo: float | None) -> dict:
    """Seccion G de la hoja Ciclo: ingresos proyectados del ciclo y margen sobre alimento."""
    f = flujo_del_ciclo(p)
    kg_corderos = f['finalizados'] * p['peso_final']
    kg_desecho = f['ovejas_desecho'] * p['peso_desecho']
    ingreso_corderos = ingreso_venta(kg_corderos, p['precio_cordero_pie'])
    ingreso_desecho = ingreso_venta(kg_desecho, p['precio_desecho_pie'])
    ingresos = ingreso_corderos + ingreso_desecho
    return {
        'kg_corderos': kg_corderos,
        'ingreso_corderos': ingreso_corderos,
        'kg_desecho': kg_desecho,
        'ingreso_desecho': ingreso_desecho,
        'ingresos': ingresos,
        'margen': ingresos - costo_ciclo if costo_ciclo is not None else None,
    }


def ingreso_de_venta_registrada(kg: float | None, precio_capturado: float | None,
                                precio_pie_referencia: float | None) -> dict:
    """Ingreso de una venta guardada en Bajas (IND-03).

    En Bajas el productor captura el precio TOTAL de la venta (ej. 3500). Si lo
    capturo, ese es el ingreso y el precio en pie sale de dividirlo entre los kg.
    Si no lo capturo, se estima con kg x precio en pie de referencia.
    """
    if precio_capturado is not None:
        precio_pie = precio_capturado / kg if kg else None
        return {'ingreso': precio_capturado, 'precio_pie_kg': precio_pie, 'estimado': False}
    ingreso = ingreso_venta(kg, precio_pie_referencia)
    return {'ingreso': ingreso, 'precio_pie_kg': precio_pie_referencia if ingreso is not None else None,
            'estimado': ingreso is not None}


# --- Consultas a la base de datos (siempre de UN rancho) ---


def contar_vientres(db: Session, rancho_id: uuid.UUID, hoy: date | None = None) -> int:
    """Hembras activas en edad reproductiva (270 dias o mas, o sin fecha de nacimiento)."""
    hoy = hoy or date.today()
    limite = hoy - timedelta(days=PARAMETROS_EXCEL['edad_primer_empadre'])
    hembras = db.query(Animal).filter(
        Animal.rancho_id == rancho_id, Animal.sexo == 'hembra', Animal.estado == 'activo').all()
    return sum(1 for h in hembras if h.fecha_nacimiento is None or h.fecha_nacimiento <= limite)


def precio_formula_rancho(db: Session, rancho_id: uuid.UUID, formula_id: uuid.UUID) -> float | None:
    """Precio por kg de una formula del rancho con los precios que capturo ESE rancho."""
    formula = db.query(Formula).filter(
        Formula.formula_id == formula_id, Formula.rancho_id == rancho_id).first()
    if formula is None:
        return None
    filas = db.query(FormulaIngrediente.porcentaje, PrecioIngrediente.precio_kg).outerjoin(
        PrecioIngrediente,
        (PrecioIngrediente.ingrediente_id == FormulaIngrediente.ingrediente_id)
        & (PrecioIngrediente.rancho_id == rancho_id),
    ).filter(FormulaIngrediente.formula_id == formula.formula_id,
             FormulaIngrediente.rancho_id == rancho_id).all()
    return precio_kg_formula([
        (float(pct), float(precio) if precio is not None else None) for pct, precio in filas])


def formulas_del_rancho(db: Session, rancho_id: uuid.UUID) -> list[dict]:
    """Formulas del rancho con su precio por kg (para elegir una por categoria)."""
    formulas = db.query(Formula).filter(Formula.rancho_id == rancho_id).order_by(Formula.nombre).all()
    return [{'formula_id': f.formula_id, 'nombre': f.nombre,
             'precio_kg': precio_formula_rancho(db, rancho_id, f.formula_id)} for f in formulas]


def categorias_con_formulas(db: Session, rancho_id: uuid.UUID,
                            formulas: dict[str, uuid.UUID] | None) -> tuple[dict, dict]:
    """Categorias con el precio de la formula elegida (o el de referencia del Excel)."""
    categorias, fuentes = dict(CATEGORIAS_EXCEL), {c: 'referencia' for c in CATEGORIAS_EXCEL}
    for clave, formula_id in (formulas or {}).items():
        if clave not in categorias or formula_id is None:
            continue
        precio = precio_formula_rancho(db, rancho_id, formula_id)
        if precio is not None:
            categorias[clave] = replace(categorias[clave], precio_kg=precio)
            fuentes[clave] = 'formula'
    return categorias, fuentes


def _ultimo_peso(db: Session, rancho_id: uuid.UUID, animal_id: uuid.UUID, fecha: date) -> float | None:
    """Ultimo peso del animal registrado hasta la fecha de la venta."""
    pesaje = db.query(Pesaje).filter(
        Pesaje.rancho_id == rancho_id, Pesaje.animal_id == animal_id, Pesaje.fecha <= fecha,
    ).order_by(Pesaje.fecha.desc()).first()
    return float(pesaje.peso_kg) if pesaje is not None else None


def ventas_del_periodo(db: Session, rancho_id: uuid.UUID, desde: date, hasta: date,
                       precio_pie_referencia: float | None = None) -> list[dict]:
    """Ventas registradas en Bajas (tipo vendido) del periodo, con kg e ingreso."""
    filas = db.query(Baja, Animal).join(Animal, Baja.animal_id == Animal.animal_id).filter(
        Baja.rancho_id == rancho_id, Animal.rancho_id == rancho_id, Baja.tipo == 'vendido',
        Baja.fecha >= desde, Baja.fecha <= hasta,
    ).order_by(Baja.fecha.desc()).all()
    ventas = []
    for baja, animal in filas:
        kg = _ultimo_peso(db, rancho_id, animal.animal_id, baja.fecha)
        precio = float(baja.precio) if baja.precio is not None else None
        ventas.append({'animal_id': animal.animal_id, 'folio': animal.folio, 'fecha': baja.fecha,
                       'comprador': baja.comprador, 'kg': kg,
                       **ingreso_de_venta_registrada(kg, precio, precio_pie_referencia)})
    return ventas


def resumen_costos(
    db: Session,
    rancho: Rancho,
    desde: date | None = None,
    hasta: date | None = None,
    vientres: int | None = None,
    formulas: dict[str, uuid.UUID] | None = None,
    otros_costos: float | None = None,
) -> dict:
    """Costo de alimentacion (ciclo y periodo), ingresos por ventas y utilidad del rancho."""
    hasta = hasta or date.today()
    desde = desde or hasta - timedelta(days=DIAS_PERIODO_DEFAULT - 1)
    if desde > hasta:
        raise ValueError('La fecha inicial no puede ser posterior a la final')
    dias_periodo = (hasta - desde).days + 1

    vientres = contar_vientres(db, rancho.rancho_id, hasta) if vientres is None else vientres
    parametros = {**PARAMETROS_EXCEL, 'hembras': vientres,
                  'dias_lactancia': rancho.dias_destete or PARAMETROS_EXCEL['dias_lactancia']}
    categorias, fuentes = categorias_con_formulas(db, rancho.rancho_id, formulas)
    tiempos = tiempos_del_ciclo(parametros)
    etapas = etapas_del_ciclo(parametros, categorias)
    total = total_de_etapas(etapas)
    costo_periodo = costo_por_periodo(total['costo'], tiempos['intervalo'], dias_periodo)

    ventas = ventas_del_periodo(db, rancho.rancho_id, desde, hasta,
                                PARAMETROS_EXCEL['precio_cordero_pie'])
    con_ingreso = [v['ingreso'] for v in ventas if v['ingreso'] is not None]
    ingresos = sum(con_ingreso) if ventas else 0.0

    return {
        'desde': desde,
        'hasta': hasta,
        'dias_periodo': dias_periodo,
        'vientres': vientres,
        'intervalo_dias': tiempos['intervalo'],
        'etapas': etapas,
        'total_ciclo': total,
        'precios_por_categoria': [
            {'clave': c, 'nombre': cat.nombre, 'kg_ms_dia': cat.kg_ms_dia, 'ms_dieta': cat.ms_dieta,
             'precio_kg': cat.precio_kg, 'fuente': fuentes[c]} for c, cat in categorias.items()],
        'costo_alimentacion_periodo': costo_periodo,
        'ventas': ventas,
        'ventas_sin_datos': len(ventas) - len(con_ingreso),
        'proyectado': resultado_proyectado(parametros, total['costo']),
        'pregunta_asesores': PREGUNTA_ASESORES,
        **utilidad(ingresos, costo_periodo, otros_costos),
    }
