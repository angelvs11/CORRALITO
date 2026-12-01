"""Inventario y promedios agregados por rancho (tarjeta IND-02, requisito RF-16).

Calcula, a partir de los registros individuales de los animales de UN rancho:

- Inventario de animales activos por sexo, raza, categoria (etapa) y estado.
- Peso promedio al nacer y al destete (y a 120 y 150 dias si hay datos).
- Ganancia diaria de peso (GDP) promedio antes del destete y en engorda.
- Dias de engorda (formula del Excel del Mtro. Melendez).
- Relacion hembras por semental.

Las cifras salen siempre de los registros individuales (nunca se capturan a mano)
y nunca se mezclan ranchos: la asociacion ve cada rancho por separado con
``resumen_por_rancho``.

Formulas:

- ganancia diaria   = (peso final - peso inicial) / dias          (AGENTS.md)
- dias de engorda   = (peso final - peso al destete) / GDP engorda (hoja Ciclo, B8)
- hembras/semental  = hembras reproductoras activas / sementales activos (RelHM)

Igual que en IND-01, todas las funciones son puras: no consultan la base de datos.
Cada animal llega como un diccionario con estas llaves (las que falten cuentan
como "sin dato"):

    rancho_id, estado, sexo, raza, etapa, estado_reproductivo, fecha_nacimiento,
    fecha_destete, peso_nacimiento, peso_destete, peso_120d, peso_150d,
    fecha_peso_final, peso_final

El router de indicadores (IND-06) solo tiene que leer los animales y pesajes del
rancho en sesion, armar estos diccionarios y llamar a ``resumen_rancho``.
Cuando no hay datos para un promedio se regresa ``None`` para que la pantalla
muestre "Sin datos".
"""
from collections import Counter
from datetime import date

SIN_DATO = 'sin dato'
# Estados reproductivos del resumen de la reunion (seccion 8.2)
ESTADOS_HEMBRA_REPRODUCTORA = ('vacia', 'gestante', 'lactancia')
ESTADO_SEMENTAL = 'semental'
PESOS = ('peso_nacimiento', 'peso_destete', 'peso_120d', 'peso_150d')


def _validar_peso(nombre, valor):
    """Revisa que un peso sea mayor a 0."""
    if valor is None or valor <= 0:
        raise ValueError(f'{nombre} debe ser mayor a 0 kg')


def promedio(valores):
    """Promedio de una lista ignorando los None. Regresa None si no hay valores."""
    limpios = [v for v in valores if v is not None]
    if not limpios:
        return None
    return sum(limpios) / len(limpios)


def ganancia_diaria(peso_inicial, peso_final, dias):
    """GDP (kg/dia) = (peso final - peso inicial) / dias."""
    _validar_peso('peso_inicial', peso_inicial)
    _validar_peso('peso_final', peso_final)
    if dias is None or dias <= 0:
        raise ValueError('dias debe ser mayor a 0')
    return (peso_final - peso_inicial) / dias


def ganancia_diaria_entre_fechas(peso_inicial, fecha_inicial, peso_final, fecha_final):
    """GDP entre dos pesajes con fecha. Regresa None si falta algun dato."""
    if None in (peso_inicial, fecha_inicial, peso_final, fecha_final):
        return None
    dias = (fecha_final - fecha_inicial).days
    if dias <= 0:
        raise ValueError('La fecha final debe ser posterior a la inicial')
    return ganancia_diaria(peso_inicial, peso_final, dias)


def dias_de_engorda(peso_final, peso_destete, gdp_engorda):
    """Dias de engorda = (peso final - peso al destete) / GDP en engorda."""
    _validar_peso('peso_final', peso_final)
    _validar_peso('peso_destete', peso_destete)
    if gdp_engorda is None or gdp_engorda <= 0:
        return None
    if peso_final < peso_destete:
        raise ValueError('El peso final no puede ser menor al peso al destete')
    return (peso_final - peso_destete) / gdp_engorda


def edad_en_meses(fecha_nacimiento, hoy):
    """Edad en meses cumplidos. Regresa None si no hay fecha de nacimiento."""
    if fecha_nacimiento is None:
        return None
    meses = (hoy.year - fecha_nacimiento.year) * 12 + hoy.month - fecha_nacimiento.month
    if hoy.day < fecha_nacimiento.day:
        meses -= 1
    return max(meses, 0)


def rango_edad(fecha_nacimiento, hoy):
    """Agrupa la edad en rangos faciles de leer para el productor."""
    meses = edad_en_meses(fecha_nacimiento, hoy)
    if meses is None:
        return SIN_DATO
    if meses < 3:
        return 'menos de 3 meses'
    if meses < 12:
        return '3 a 12 meses'
    return '12 meses o mas'


def animales_activos_del_rancho(animales, rancho_id):
    """Filtra los animales activos de un solo rancho (no mezcla productores).

    Los vendidos, muertos y de desecho se quedan en el historial pero no
    cuentan en el inventario vivo.
    """
    return [a for a in animales
            if a.get('rancho_id') == rancho_id and a.get('estado') == 'activo']


def _contar(animales, campo):
    """Cuenta cuantos animales hay por cada valor de un campo."""
    return dict(Counter(a.get(campo) or SIN_DATO for a in animales))


def relacion_hembras_por_semental(hembras, sementales):
    """Hembras reproductoras por cada semental. None si no hay sementales."""
    if hembras < 0 or sementales < 0:
        raise ValueError('Los conteos no pueden ser negativos')
    if sementales == 0:
        return None
    return hembras / sementales


def _contar_reproductores(activos):
    """Regresa (hembras reproductoras, sementales) de una lista de animales activos."""
    hembras = sum(1 for a in activos if a.get('sexo') == 'hembra'
                  and a.get('estado_reproductivo') in ESTADOS_HEMBRA_REPRODUCTORA)
    sementales = sum(1 for a in activos if a.get('sexo') == 'macho'
                     and a.get('estado_reproductivo') == ESTADO_SEMENTAL)
    return hembras, sementales


def inventario(animales, rancho_id, hoy=None):
    """Inventario de animales activos del rancho por sexo, raza, categoria, estado y edad."""
    hoy = hoy or date.today()
    activos = animales_activos_del_rancho(animales, rancho_id)
    hembras, sementales = _contar_reproductores(activos)
    return {
        'total': len(activos),
        'por_sexo': _contar(activos, 'sexo'),
        'por_raza': _contar(activos, 'raza'),
        'por_categoria': _contar(activos, 'etapa'),
        'por_estado_reproductivo': _contar(activos, 'estado_reproductivo'),
        'por_edad': dict(Counter(rango_edad(a.get('fecha_nacimiento'), hoy) for a in activos)),
        'hembras_reproductoras': hembras,
        'sementales': sementales,
        'hembras_por_semental': relacion_hembras_por_semental(hembras, sementales),
    }


def _gdp_segura(peso_inicial, fecha_inicial, peso_final, fecha_final):
    """GDP de un animal; si su registro esta mal capturado regresa None.

    Asi un solo animal con fechas o pesos erroneos no tumba el reporte del rancho.
    """
    try:
        return ganancia_diaria_entre_fechas(peso_inicial, fecha_inicial, peso_final, fecha_final)
    except ValueError:
        return None


def _gdp_predestete(animal):
    """GDP del nacimiento al destete de un animal."""
    return _gdp_segura(
        animal.get('peso_nacimiento'), animal.get('fecha_nacimiento'),
        animal.get('peso_destete'), animal.get('fecha_destete'))


def _gdp_engorda(animal):
    """GDP del destete al ultimo pesaje (peso final) de un animal."""
    return _gdp_segura(
        animal.get('peso_destete'), animal.get('fecha_destete'),
        animal.get('peso_final'), animal.get('fecha_peso_final'))


def promedios(animales, rancho_id):
    """Promedios de pesos, GDP y dias de engorda de los animales activos del rancho."""
    activos = animales_activos_del_rancho(animales, rancho_id)
    resultado = {f'{p}_promedio': promedio([a.get(p) for a in activos]) for p in PESOS}
    gdp_engorda = promedio([_gdp_engorda(a) for a in activos])
    peso_final = promedio([a.get('peso_final') for a in activos if _gdp_engorda(a) is not None])
    peso_destete = promedio([a.get('peso_destete') for a in activos if _gdp_engorda(a) is not None])
    resultado['gdp_predestete_promedio'] = promedio([_gdp_predestete(a) for a in activos])
    resultado['gdp_engorda_promedio'] = gdp_engorda
    resultado['dias_engorda_promedio'] = None
    if gdp_engorda and gdp_engorda > 0 and peso_final >= peso_destete:
        resultado['dias_engorda_promedio'] = dias_de_engorda(peso_final, peso_destete, gdp_engorda)
    return resultado


def resumen_rancho(animales, rancho_id, hoy=None):
    """Inventario + promedios de un rancho de una vez (para el panel IND-06)."""
    return {
        'inventario': inventario(animales, rancho_id, hoy),
        'promedios': promedios(animales, rancho_id),
    }


def resumen_por_rancho(animales, rancho_ids, hoy=None):
    """Resumen de varios ranchos, cada uno por separado (vista de asociacion/tecnico).

    Regresa un diccionario {rancho_id: resumen}. Nunca suma ranchos entre si.
    El router debe pasar solo los ranchos que el usuario tiene permiso de ver.
    """
    return {rancho_id: resumen_rancho(animales, rancho_id, hoy) for rancho_id in rancho_ids}


# --- Conversion desde los modelos de la BD (Animal + Pesaje, CORE-07 / PES-02) ---

# tipo del Pesaje -> llave del diccionario del animal
TIPOS_PESAJE = {
    'nacimiento': 'peso_nacimiento',
    'destete': 'peso_destete',
    '120d': 'peso_120d',
    '150d': 'peso_150d',
}


def registro_desde_modelos(animal, pesajes):
    """Arma el diccionario de un animal a partir de su fila Animal y sus Pesaje.

    - peso_nacimiento / peso_destete / peso_120d / peso_150d salen del pesaje de ese tipo.
    - fecha_destete es la fecha del pesaje de destete.
    - peso_final es el ultimo pesaje posterior al destete (para GDP en engorda).
    No consulta la BD: el router le pasa el animal y la lista de sus pesajes.
    """
    raza = getattr(animal, 'raza', None)
    registro = {
        'rancho_id': animal.rancho_id,
        'estado': animal.estado,
        'sexo': animal.sexo,
        'raza': getattr(raza, 'nombre', None),
        'etapa': animal.etapa,
        'estado_reproductivo': animal.estado_reproductivo,
        'fecha_nacimiento': animal.fecha_nacimiento,
    }
    ordenados = sorted(pesajes, key=lambda p: p.fecha)
    for pesaje in ordenados:
        llave = TIPOS_PESAJE.get(pesaje.tipo)
        if llave:
            registro[llave] = float(pesaje.peso_kg)
            if llave == 'peso_destete':
                registro['fecha_destete'] = pesaje.fecha
    if registro.get('fecha_destete'):
        posteriores = [p for p in ordenados if p.fecha > registro['fecha_destete']]
        if posteriores:
            registro['peso_final'] = float(posteriores[-1].peso_kg)
            registro['fecha_peso_final'] = posteriores[-1].fecha
    return registro


def registros_desde_modelos(animales, pesajes):
    """Convierte listas de Animal y Pesaje en los diccionarios que usa este modulo."""
    por_animal = {}
    for pesaje in pesajes:
        por_animal.setdefault(pesaje.animal_id, []).append(pesaje)
    return [registro_desde_modelos(a, por_animal.get(a.animal_id, [])) for a in animales]
