"""Calculos de indicadores reproductivos del rancho (tarjeta IND-01).

Formulas tomadas del Excel "Proyeccion de la produccion ovina" del Mtro. Melendez:

- % prenez        = hembras prenadas / hembras expuestas al empadre
- % partos        = hembras paridas / hembras prenadas
- prolificidad    = crias nacidas / partos (hembras paridas)
- % mortalidad    = crias muertas entre nacimiento y destete / crias nacidas
- % crias al destete = crias destetadas / crias nacidas

Todas las funciones son puras: reciben numeros y regresan numeros, no consultan la
base de datos. Asi se pueden probar sin BD y despues el router de indicadores solo
tiene que contar los registros del rancho y pasarlos aqui.

Los porcentajes se regresan como proporcion (0.88 = 88 %). Para mostrarlos en
pantalla usa ``a_porcentaje``. Cuando el denominador es 0 (por ejemplo, un rancho
que aun no tiene partos) se regresa ``None`` para que la pantalla muestre "Sin datos".
"""

META_MORTALIDAD = 0.03  # Arriba de 3 % de mortalidad al nacimiento se muestra alerta


def _validar_conteo(nombre, valor):
    """Revisa que un conteo no sea negativo."""
    if valor is None or valor < 0:
        raise ValueError(f'{nombre} debe ser un numero mayor o igual a 0')


def _dividir(numerador, denominador):
    """Divide y regresa None si el denominador es 0."""
    if denominador == 0:
        return None
    return numerador / denominador


def porcentaje_prenez(prenadas, expuestas):
    """% de prenez = hembras prenadas / hembras expuestas al empadre."""
    _validar_conteo('prenadas', prenadas)
    _validar_conteo('expuestas', expuestas)
    if prenadas > expuestas:
        raise ValueError('No puede haber mas prenadas que hembras expuestas')
    return _dividir(prenadas, expuestas)


def porcentaje_partos(paridas, prenadas):
    """% de partos = hembras paridas / hembras prenadas."""
    _validar_conteo('paridas', paridas)
    _validar_conteo('prenadas', prenadas)
    if paridas > prenadas:
        raise ValueError('No puede haber mas paridas que hembras prenadas')
    return _dividir(paridas, prenadas)


def prolificidad(crias_nacidas, partos):
    """Prolificidad = crias nacidas / partos (promedio de crias por parto)."""
    _validar_conteo('crias_nacidas', crias_nacidas)
    _validar_conteo('partos', partos)
    return _dividir(crias_nacidas, partos)


def porcentaje_mortalidad_predestete(crias_muertas, crias_nacidas):
    """% de mortalidad = crias muertas entre nacimiento y destete / crias nacidas."""
    _validar_conteo('crias_muertas', crias_muertas)
    _validar_conteo('crias_nacidas', crias_nacidas)
    if crias_muertas > crias_nacidas:
        raise ValueError('No puede haber mas crias muertas que nacidas')
    return _dividir(crias_muertas, crias_nacidas)


def porcentaje_crias_al_destete(crias_destetadas, crias_nacidas):
    """% de crias que llegan vivas al destete = crias destetadas / crias nacidas."""
    _validar_conteo('crias_destetadas', crias_destetadas)
    _validar_conteo('crias_nacidas', crias_nacidas)
    if crias_destetadas > crias_nacidas:
        raise ValueError('No puede haber mas crias destetadas que nacidas')
    return _dividir(crias_destetadas, crias_nacidas)


def mortalidad_en_alerta(mortalidad):
    """Regresa True si la mortalidad pasa la meta de 3 %."""
    return mortalidad is not None and mortalidad > META_MORTALIDAD


def a_porcentaje(proporcion, decimales=1):
    """Convierte 0.88 en 88.0 para mostrarlo en pantalla. None se queda como None."""
    if proporcion is None:
        return None
    return round(proporcion * 100, decimales)


def resumen_reproductivo(expuestas, prenadas, paridas, crias_nacidas, crias_destetadas):
    """Calcula todos los indicadores de IND-01 de una vez (para el panel IND-06).

    Recibe los conteos de un rancho en un periodo (mes o anio) y regresa un
    diccionario con cada indicador como proporcion.
    """
    crias_muertas = crias_nacidas - crias_destetadas
    mortalidad = porcentaje_mortalidad_predestete(crias_muertas, crias_nacidas)
    return {
        'porcentaje_prenez': porcentaje_prenez(prenadas, expuestas),
        'porcentaje_partos': porcentaje_partos(paridas, prenadas),
        'prolificidad': prolificidad(crias_nacidas, paridas),
        'porcentaje_mortalidad_predestete': mortalidad,
        'porcentaje_crias_al_destete': porcentaje_crias_al_destete(
            crias_destetadas, crias_nacidas),
        'alerta_mortalidad': mortalidad_en_alerta(mortalidad),
    }
