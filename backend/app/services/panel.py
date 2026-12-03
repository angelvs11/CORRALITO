"""Panel de reportes de inicio para Productor y Asociacion (tarjeta IND-06).

Este modulo NO recalcula indicadores: solo junta lo que ya calculan otros servicios
y lo acomoda en tarjetas para la pantalla de inicio.

- Inventario por categoria ........ services/inventario.py (IND-02, resumen_rancho)
- Indicadores reproductivos ....... services/indicadores.py (IND-01, resumen_reproductivo)
- Mortalidad ...................... services/bajas_service.py (IND-03, mortalidad_al_nacimiento)
- Alertas de desecho .............. services/desecho.py (IND-04, alertas_desecho)
- Costos y utilidad ............... services/costos.py (IND-05, resumen_costos)
- Partos del mes .................. tabla nacimientos (CORE-01); pantalla de NAC-01 (Fredy)
- Crias por destetar .............. DES-01 (Javier)

Si el modulo de un companero todavia no existe (no hay ruta registrada en la app),
su tarjeta se muestra igual con "Proximamente" y sin romper la pantalla.

Seguridad (AGENTS.md / RNF-02): el panel solo recibe el rancho activo y la lista de
ranchos que ya valido ``resolver_contexto_rancho`` en el servidor. Nunca lee un
rancho_id de la URL. Los ranchos de una asociacion se resumen cada uno por separado,
nunca sumados.
"""
import logging
import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.security import ROLES_MULTI_RANCHO
from app.models.animal import Animal
from app.models.nacimiento import Nacimiento
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.services import costos, desecho, indicadores, inventario
from app.services.bajas_service import DIAS_PERIODO_MORTALIDAD, mortalidad_al_nacimiento

log = logging.getLogger(__name__)

SIN_DATOS = 'Sin datos'
PROXIMAMENTE = 'Proximamente'

# Ruta de detalle de cada tarjeta. Las de otros companeros se activan solas
# cuando su router quede registrado en app/main.py.
RUTA_INVENTARIO = '/animales'
RUTA_PARTOS = '/nacimientos'  # NAC-01 (Fredy)
RUTA_DESTETE = '/destete'  # DES-01 (Javier)
RUTA_MORTALIDAD = '/bajas'
RUTA_INDICADORES = '/indicadores'
RUTA_DESECHO = '/desecho'
RUTA_COSTOS = '/costos'

NOMBRES_CATEGORIA = {'sin dato': 'Sin categoria'}


def rutas_de_la_app(app) -> set[str]:
    """Rutas registradas en la app (para saber que modulos ya existen)."""
    return {getattr(ruta, 'path', '') for ruta in app.routes}


def ruta_disponible(rutas: set[str], ruta: str) -> bool:
    """True si la app ya tiene una pantalla en esa ruta (o debajo de ella)."""
    return any(r == ruta or r.startswith(ruta + '/') for r in rutas)


def _tarjeta(clave, titulo, href, valor=None, detalle=None, lineas=None, alerta=False,
             estado='ok', etiquetas=None):
    """Arma el diccionario de una tarjeta del panel."""
    if estado == 'sin_datos':
        valor = SIN_DATOS
    elif estado == 'proximamente':
        valor = PROXIMAMENTE
    return {
        'clave': clave,
        'titulo': titulo,
        'href': href,
        'valor': valor,
        'detalle': detalle,
        'lineas': lineas or [],
        'etiquetas': etiquetas or [],
        'alerta': alerta,
        'estado': estado,
    }


def _seguro(funcion, *args, **kwargs):
    """Llama a un servicio y, si falla, regresa None para no tumbar el panel."""
    try:
        return funcion(*args, **kwargs)
    except Exception:  # noqa: BLE001 - el panel nunca debe romper la pantalla
        log.exception('IND-06: fallo %s', getattr(funcion, '__name__', funcion))
        return None


# --- Lecturas de la BD del rancho en sesion ---


def animales_del_rancho(db: Session, rancho_id: uuid.UUID) -> list[Animal]:
    """Todos los animales del rancho (activos y dados de baja)."""
    return db.query(Animal).filter(Animal.rancho_id == rancho_id).all()


def pesajes_del_rancho(db: Session, rancho_id: uuid.UUID) -> list[Pesaje]:
    """Pesajes de los animales del rancho."""
    return db.query(Pesaje).filter(Pesaje.rancho_id == rancho_id).all()


def partos_entre(db: Session, rancho_id: uuid.UUID, desde: date, hasta: date) -> list[Nacimiento]:
    """Partos (tabla nacimientos) del rancho entre dos fechas."""
    return db.query(Nacimiento).filter(
        Nacimiento.rancho_id == rancho_id,
        Nacimiento.fecha_parto >= desde,
        Nacimiento.fecha_parto <= hasta,
    ).all()


def inicio_de_mes(hoy: date) -> date:
    """Primer dia del mes de ``hoy``."""
    return hoy.replace(day=1)


# --- Conteos para IND-01 (las formulas viven en indicadores.py) ---


def conteos_reproductivos(db: Session, rancho: Rancho, animales: list[Animal], hoy: date) -> dict:
    """Conteos del ultimo anio para alimentar ``indicadores.resumen_reproductivo``.

    - expuestas: vientres (hembras activas en edad reproductiva), igual que IND-05.
    - paridas: hembras distintas con parto en el periodo.
    - prenadas: hembras que parieron en el periodo o que hoy estan gestantes.
    - crias nacidas / destetadas: las mismas que usa la mortalidad de IND-03.
    """
    desde = hoy - timedelta(days=DIAS_PERIODO_MORTALIDAD)
    partos = partos_entre(db, rancho.rancho_id, desde, hoy)
    paridas = {p.madre_id for p in partos}
    gestantes = {a.animal_id for a in animales
                 if desecho.es_hembra_activa(a) and (a.estado_reproductivo or '').strip().lower() == 'gestante'}
    mortalidad = mortalidad_al_nacimiento(db, rancho, hoy=hoy)
    return {
        'expuestas': costos.contar_vientres(db, rancho.rancho_id, hoy),
        'prenadas': len(paridas | gestantes),
        'paridas': len(paridas),
        'crias_nacidas': mortalidad['crias_nacidas'],
        'crias_destetadas': mortalidad['crias_nacidas'] - mortalidad['crias_muertas'],
    }


def indicadores_del_rancho(db: Session, rancho: Rancho, animales: list[Animal], hoy: date) -> dict | None:
    """Conteos + indicadores de IND-01. None si aun no hay partos ni gestantes."""
    conteos = conteos_reproductivos(db, rancho, animales, hoy)
    if conteos['prenadas'] == 0 or conteos['expuestas'] == 0:
        return None
    resultado = indicadores.resumen_reproductivo(**conteos)
    return {'conteos': conteos, **resultado}


# --- Tarjetas del rancho activo ---


def _formato_porcentaje(proporcion) -> str:
    """0.88 -> '88.0 %'."""
    valor = indicadores.a_porcentaje(proporcion)
    return SIN_DATOS if valor is None else f'{valor} %'


def _formato_dinero(valor) -> str:
    """12345.6 -> '$12,346'."""
    signo = '-' if valor < 0 else ''
    return f'{signo}${abs(valor):,.0f}'


def tarjeta_inventario(registros, rancho_id, hoy) -> dict:
    """Inventario activo por sexo y categoria (IND-02)."""
    resumen = inventario.resumen_rancho(registros, rancho_id, hoy)['inventario']
    if resumen['total'] == 0:
        return _tarjeta('inventario', 'Inventario', RUTA_INVENTARIO, estado='sin_datos')
    por_sexo = resumen['por_sexo']
    etiquetas = [
        {'clase': 'hembra', 'texto': f"Hembras: {por_sexo.get('hembra', 0)}"},
        {'clase': 'macho', 'texto': f"Machos: {por_sexo.get('macho', 0)}"},
    ]
    lineas = [f'{NOMBRES_CATEGORIA.get(cat, cat).capitalize()}: {n}'
              for cat, n in sorted(resumen['por_categoria'].items())]
    return _tarjeta('inventario', 'Inventario', RUTA_INVENTARIO, valor=resumen['total'],
                    detalle='animales activos', lineas=lineas, etiquetas=etiquetas)


def tarjeta_partos(db, rancho_id, hoy, rutas) -> dict:
    """Partos del mes en curso (datos de nacimientos; pantalla de NAC-01)."""
    href = RUTA_PARTOS if ruta_disponible(rutas, RUTA_PARTOS) else None
    partos = partos_entre(db, rancho_id, inicio_de_mes(hoy), hoy)
    nota = None if href else 'Pantalla de partos: proximamente (NAC-01)'
    if not partos:
        return _tarjeta('partos', 'Partos del mes', href, estado='sin_datos',
                        lineas=[nota] if nota else [])
    crias = sum(p.crias_nacidas or 0 for p in partos)
    lineas = [f'{crias} crias nacidas'] + ([nota] if nota else [])
    return _tarjeta('partos', 'Partos del mes', href, valor=len(partos),
                    detalle='partos este mes', lineas=lineas)


def tarjeta_destete(rutas) -> dict:
    """Crias por destetar (DES-01). Proximamente mientras no exista su pantalla."""
    if ruta_disponible(rutas, RUTA_DESTETE):
        return _tarjeta('destete', 'Crias por destetar', RUTA_DESTETE,
                        valor='Ver', detalle='lista de destete (75 dias)')
    return _tarjeta('destete', 'Crias por destetar', None, estado='proximamente',
                    lineas=['Se activa con la alerta de destete (DES-01)'])


def tarjeta_mortalidad(db, rancho, hoy) -> dict:
    """% de mortalidad al nacimiento del ultimo anio (IND-03)."""
    datos = mortalidad_al_nacimiento(db, rancho, hoy=hoy)
    if datos['porcentaje'] is None:
        return _tarjeta('mortalidad', 'Mortalidad', RUTA_MORTALIDAD, estado='sin_datos')
    lineas = [f"{datos['crias_muertas']} de {datos['crias_nacidas']} crias (ultimo anio)",
              f"Meta: maximo {datos['meta_porcentaje']} %"]
    return _tarjeta('mortalidad', 'Mortalidad', RUTA_MORTALIDAD, valor=f"{datos['porcentaje']} %",
                    detalle='crias muertas antes del destete', lineas=lineas,
                    alerta=datos['alerta'])


def tarjeta_indicadores(datos: dict | None) -> dict:
    """% prenez, % partos y prolificidad (IND-01)."""
    if datos is None:
        return _tarjeta('indicadores', 'Indicadores reproductivos', RUTA_INDICADORES,
                        estado='sin_datos', lineas=['Faltan partos o hembras gestantes'])
    prolificidad = datos['prolificidad']
    lineas = [
        f"Prenez: {_formato_porcentaje(datos['porcentaje_prenez'])}",
        f"Partos: {_formato_porcentaje(datos['porcentaje_partos'])}",
        f"Prolificidad: {SIN_DATOS if prolificidad is None else round(prolificidad, 2)} crias/parto",
    ]
    return _tarjeta('indicadores', 'Indicadores reproductivos', RUTA_INDICADORES,
                    valor=_formato_porcentaje(datos['porcentaje_prenez']),
                    detalle='de prenez (ultimo anio)', lineas=lineas)


def tarjeta_desecho(db, rancho, hoy, hay_animales) -> dict:
    """Hembras para revisar desecho (IND-04). Absorbe el contador que habia en inicio."""
    if not hay_animales:
        return _tarjeta('desecho', 'Revisar para desecho', RUTA_DESECHO, estado='sin_datos')
    totales = desecho.contar_por_tipo(desecho.alertas_desecho(db, rancho, hoy))
    lineas = [f"Vientres improductivos: {totales[desecho.IMPRODUCTIVA]}",
              f"Malas madres: {totales[desecho.MALA_MADRE]}"]
    return _tarjeta('desecho', 'Revisar para desecho', RUTA_DESECHO, valor=totales['total'],
                    detalle='hembras por revisar', lineas=lineas, alerta=totales['total'] > 0)


def tarjeta_costos(db, rancho, hoy, hay_animales) -> dict:
    """Utilidad del ultimo anio (IND-05)."""
    datos = _seguro(costos.resumen_costos, db, rancho, hasta=hoy) if hay_animales else None
    if not datos or datos.get('utilidad') is None:
        return _tarjeta('costos', 'Costos y utilidad', RUTA_COSTOS, estado='sin_datos',
                        lineas=['Captura precios de ingredientes para calcular'] if hay_animales else [])
    lineas = [f"Ingresos: {_formato_dinero(datos['ingresos'])}",
              f"Alimentacion: {_formato_dinero(datos['costo_alimentacion'])}"]
    if datos.get('solo_alimentacion'):
        lineas.append('Solo incluye alimentacion')
    return _tarjeta('costos', 'Costos y utilidad', RUTA_COSTOS, valor=_formato_dinero(datos['utilidad']),
                    detalle='utilidad (ultimo anio)', lineas=lineas, alerta=datos['utilidad'] < 0)


def _tarjeta_o_error(clave, titulo, href, funcion, *args):
    """Ejecuta una tarjeta; si su servicio falla, la muestra en "Sin datos"."""
    tarjeta = _seguro(funcion, *args)
    return tarjeta or _tarjeta(clave, titulo, href, estado='sin_datos')


def tarjetas_del_rancho(db: Session, rancho: Rancho, rutas: set[str], hoy: date | None = None) -> list[dict]:
    """Todas las tarjetas del panel para UN rancho (el rancho activo)."""
    hoy = hoy or date.today()
    animales = animales_del_rancho(db, rancho.rancho_id)
    registros = inventario.registros_desde_modelos(animales, pesajes_del_rancho(db, rancho.rancho_id))
    hay_animales = bool(animales)
    datos_ind = _seguro(indicadores_del_rancho, db, rancho, animales, hoy) if hay_animales else None
    return [
        _tarjeta_o_error('inventario', 'Inventario', RUTA_INVENTARIO,
                         tarjeta_inventario, registros, rancho.rancho_id, hoy),
        _tarjeta_o_error('partos', 'Partos del mes', None, tarjeta_partos, db, rancho.rancho_id, hoy, rutas),
        tarjeta_destete(rutas),
        _tarjeta_o_error('mortalidad', 'Mortalidad', RUTA_MORTALIDAD, tarjeta_mortalidad, db, rancho, hoy),
        tarjeta_indicadores(datos_ind),
        _tarjeta_o_error('desecho', 'Revisar para desecho', RUTA_DESECHO,
                         tarjeta_desecho, db, rancho, hoy, hay_animales),
        tarjeta_costos(db, rancho, hoy, hay_animales),
    ]


# --- Resumen por rancho afiliado (asociacion / tecnico) ---


def resumen_corto(db: Session, rancho: Rancho, hoy: date) -> dict:
    """Resumen de UN rancho afiliado: cifras clave, sin sumarlo con otros ranchos."""
    animales = animales_del_rancho(db, rancho.rancho_id)
    activos = [a for a in animales if (a.estado or '').lower() == 'activo']
    partos_mes = partos_entre(db, rancho.rancho_id, inicio_de_mes(hoy), hoy)
    mortalidad = _seguro(mortalidad_al_nacimiento, db, rancho, hoy=hoy) or {}
    alertas = _seguro(desecho.alertas_desecho, db, rancho, hoy) if activos else []
    porcentaje = mortalidad.get('porcentaje')
    return {
        'rancho_id': rancho.rancho_id,
        'nombre': rancho.nombre,
        'municipio': rancho.municipio,
        'animales': len(activos) if activos else SIN_DATOS,
        'partos_mes': len(partos_mes) if partos_mes else SIN_DATOS,
        'mortalidad': SIN_DATOS if porcentaje is None else f'{porcentaje} %',
        'alerta_mortalidad': bool(mortalidad.get('alerta')),
        'desecho': len(alertas or []) if activos else SIN_DATOS,
    }


def armar_panel(db: Session, usuario, rancho_activo: Rancho | None, ranchos: list[Rancho],
                rutas: set[str], hoy: date | None = None) -> dict:
    """Datos completos del panel segun el rol del usuario en sesion.

    ``rancho_activo`` y ``ranchos`` deben venir de ``resolver_contexto_rancho``
    (validados en el servidor): productor y trabajador solo traen su rancho.
    """
    hoy = hoy or date.today()
    es_multi = usuario.rol in ROLES_MULTI_RANCHO
    return {
        'hoy': hoy,
        'tarjetas': tarjetas_del_rancho(db, rancho_activo, rutas, hoy) if rancho_activo else [],
        'ranchos_afiliados': [resumen_corto(db, r, hoy) for r in ranchos] if es_multi else [],
        'es_multi_rancho': es_multi,
    }
