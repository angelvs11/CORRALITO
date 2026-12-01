"""Pruebas de costos de alimentacion, ingresos y utilidad del rancho (IND-05, RF-18).

Valores de referencia: Excel "Proyeccion de la produccion ovina" del Mtro. Melendez,
hoja Ciclo, tabla F, para 10 vientres iniciales. El Excel muestra numeros
redondeados, por eso se compara con pytest.approx.
"""
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.animal import Animal
from app.models.baja import Baja
from app.models.formula import Formula, FormulaIngrediente
from app.models.ingrediente import Ingrediente, PrecioIngrediente
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.services import costos as cs
from app.services.auth_service import registrar_usuario

P = cs.PARAMETROS_EXCEL  # 10 vientres, igual que la hoja Parametros

# Hoja Ciclo, tabla F (valores exactos que calcula el Excel)
TABLA_F_EXCEL = {
    'empadre': (10, 35, 420, 466.6667, 840),
    'gestacion': (8.8, 150, 1848, 2053.3333, 3696),
    'vacias': (1.2, 210, 302.4, 336, 604.8),
    'lactancia': (8.36, 60, 1003.2, 1114.6667, 3121.0667),
    'creep': (11.913, 60, 107.217, 120.4685, 963.7483),
    'descanso': (9.6986, 30, 349.1507, 387.9452, 698.3014),
    'sementales': (1, 275, 440, 488.8889, 977.7778),
    'engorda': (9.1713, 112, 1335.3392, 1500.3811, 9752.4773),
    'recria': (1.9454, 210, 408.5391, 453.9323, 1361.797),
}


def _etapa(etapas, clave):
    return next(e for e in etapas if e['clave'] == clave)


# --- Formulas basicas ---


def test_kg_tal_como_se_ofrece_divide_entre_la_materia_seca():
    assert cs.kg_tal_como_se_ofrece(1.3, 0.89) == pytest.approx(1.4607, rel=1e-4)
    # Tambien acepta el % escrito como 89
    assert cs.kg_tal_como_se_ofrece(1.3, 89) == pytest.approx(1.4607, rel=1e-4)


@pytest.mark.parametrize('ms', [0, None, -0.5])
def test_materia_seca_invalida_lanza_error(ms):
    with pytest.raises(ValueError):
        cs.kg_tal_como_se_ofrece(10, ms)


def test_precio_de_formula_pesado_por_inclusion():
    # 60 % maiz a $6 + 40 % pasta de soya a $10 = $7.60/kg
    assert cs.precio_kg_formula([(60, 6.0), (40, 10.0)]) == pytest.approx(7.6)


def test_precio_de_formula_sin_datos_regresa_none():
    assert cs.precio_kg_formula([]) is None
    assert cs.precio_kg_formula([(60, 6.0), (40, None)]) is None  # falta un precio


def test_ingreso_de_venta_es_kg_por_precio_en_pie():
    assert cs.ingreso_venta(45, 50) == 2250
    assert cs.ingreso_venta(None, 50) is None


def test_utilidad_solo_alimentacion_muestra_aviso():
    res = cs.utilidad(ingresos=30000, costo_alimentacion=22016)
    assert res['utilidad'] == pytest.approx(7984)
    assert res['solo_alimentacion'] is True
    assert 'medicinas, mano de obra, transporte' in res['aviso']


def test_utilidad_con_otros_costos_ya_no_muestra_aviso():
    res = cs.utilidad(ingresos=30000, costo_alimentacion=22016, otros_costos=5000)
    assert res['utilidad'] == pytest.approx(2984)
    assert res['aviso'] is None


def test_utilidad_sin_datos_regresa_none():
    assert cs.utilidad(None, 100)['utilidad'] is None


# --- Hoja Ciclo con los valores del Excel (10 vientres) ---


def test_tiempos_del_ciclo_como_el_excel():
    t = cs.tiempos_del_ciclo(P)
    assert t['intervalo'] == 275
    assert t['dias_engorda'] == pytest.approx(112)
    assert t['dias_recria'] == 210


@pytest.mark.parametrize('clave', list(TABLA_F_EXCEL))
def test_cada_etapa_igual_a_la_tabla_f(clave):
    animales, dias, kg_ms, kg_tco, costo = TABLA_F_EXCEL[clave]
    e = _etapa(cs.etapas_del_ciclo(P), clave)
    assert e['animales'] == pytest.approx(animales, rel=1e-4)
    assert e['dias'] == pytest.approx(dias)
    assert e['kg_ms'] == pytest.approx(kg_ms, rel=1e-4)
    assert e['kg_tco'] == pytest.approx(kg_tco, rel=1e-4)
    assert e['costo'] == pytest.approx(costo, rel=1e-4)


def test_engorda_corderos_como_el_resumen_de_la_reunion():
    e = _etapa(cs.etapas_del_ciclo(P), 'engorda')
    assert e['animales'] == pytest.approx(9.2, abs=0.05)
    assert e['dias'] == pytest.approx(112)
    assert e['kg_ms_dia'] == 1.3
    assert e['kg_ms'] == pytest.approx(1335, abs=1)
    assert e['kg_tco'] == pytest.approx(1500, abs=1)
    assert e['costo'] == pytest.approx(9752, abs=1)


def test_costo_total_del_ciclo_para_10_vientres():
    total = cs.total_de_etapas(cs.etapas_del_ciclo(P))
    assert total['kg_ms'] == pytest.approx(6214, abs=1)
    assert total['kg_tco'] == pytest.approx(6922, abs=1)
    assert total['costo'] == pytest.approx(22016, abs=1)


def test_seccion_g_ingresos_y_margen_sobre_alimento():
    costo = cs.total_de_etapas(cs.etapas_del_ciclo(P))['costo']
    g = cs.resultado_proyectado(P, costo)
    assert g['ingreso_corderos'] == pytest.approx(20321.15, abs=0.01)
    assert g['ingreso_desecho'] == pytest.approx(1898.63, abs=0.01)
    assert g['margen'] == pytest.approx(203.81, abs=0.01)


def test_si_falta_precio_el_total_queda_sin_datos():
    sin_precio = {**cs.CATEGORIAS_EXCEL,
                  'engorda': cs.Categoria('Cordero en engorda', 1.3, 0.89, None)}
    etapas = cs.etapas_del_ciclo(P, sin_precio)
    assert _etapa(etapas, 'engorda')['costo'] is None
    assert cs.total_de_etapas(etapas)['costo'] is None


def test_costo_del_periodo_prorratea_el_ciclo():
    # Un anio entero son 365/275 ciclos
    assert cs.costo_por_periodo(22016, 275, 365) == pytest.approx(22016 * 365 / 275)
    assert cs.costo_por_periodo(None, 275, 365) is None


# --- Ventas registradas en Bajas ---


def test_venta_con_precio_capturado_usa_ese_precio():
    venta = cs.ingreso_de_venta_registrada(kg=45, precio_capturado=2700, precio_pie_referencia=50)
    assert venta == {'ingreso': 2700, 'precio_pie_kg': 60, 'estimado': False}


def test_venta_sin_precio_se_estima_con_kg_por_precio_en_pie():
    venta = cs.ingreso_de_venta_registrada(kg=40, precio_capturado=None, precio_pie_referencia=50)
    assert venta == {'ingreso': 2000, 'precio_pie_kg': 50, 'estimado': True}


def test_venta_sin_precio_ni_peso_no_suma():
    venta = cs.ingreso_de_venta_registrada(kg=None, precio_capturado=None, precio_pie_referencia=50)
    assert venta['ingreso'] is None and venta['estimado'] is False


# --- Pantalla y API con base de datos ---


@pytest.fixture()
def cliente_y_db():
    """TestClient con BD SQLite en memoria aislada por prueba."""
    engine = create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}},
    )
    Base.metadata.create_all(engine)
    sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    def override_get_db():
        yield sesion

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield cliente, sesion
    app.dependency_overrides.clear()
    sesion.close()


def _productor(sesion, correo, rancho, dias_destete=60):
    """Registra un productor con su rancho (destete a 60 dias como el Excel)."""
    usuario = registrar_usuario(
        sesion, nombre='Monica', correo=correo, contrasena='Password123!',
        rol='productor', nombre_rancho=rancho)
    sesion.get(Rancho, usuario.rancho_id).dias_destete = dias_destete
    sesion.commit()
    return usuario


def _entrar(cliente, correo):
    cliente.post('/api/auth/login', json={'correo': correo, 'contrasena': 'Password123!'})


def _vientres_bd(sesion, rancho_id, cuantos):
    """Hembras adultas activas (3 anios) del rancho."""
    for i in range(cuantos):
        sesion.add(Animal(rancho_id=rancho_id, folio=f'V{i:03d}', sexo='hembra',
                          fecha_nacimiento=date.today() - timedelta(days=1100)))
    sesion.commit()


def _venta_bd(sesion, rancho_id, folio, kg, precio, hace_dias=10):
    """Cordero vendido (baja tipo vendido) con su ultimo pesaje."""
    animal = Animal(rancho_id=rancho_id, folio=folio, sexo='macho', estado='vendido',
                    fecha_nacimiento=date.today() - timedelta(days=hace_dias + 170),
                    fecha_baja=date.today() - timedelta(days=hace_dias))
    sesion.add(animal)
    sesion.flush()
    if kg is not None:
        sesion.add(Pesaje(rancho_id=rancho_id, animal_id=animal.animal_id, peso_kg=kg,
                          fecha=date.today() - timedelta(days=hace_dias + 1)))
    sesion.add(Baja(rancho_id=rancho_id, animal_id=animal.animal_id, tipo='vendido',
                    fecha=date.today() - timedelta(days=hace_dias), precio=precio,
                    comprador='Engordadora'))
    sesion.commit()
    return animal


def _formula_bd(sesion, rancho_id, nombre, ingredientes):
    """Formula del rancho con sus ingredientes [(nombre, % inclusion, precio del rancho)]."""
    formula = Formula(rancho_id=rancho_id, nombre=nombre)
    sesion.add(formula)
    sesion.flush()
    for nombre_ing, pct, precio in ingredientes:
        ing = sesion.query(Ingrediente).filter_by(nombre=nombre_ing).first()
        if ing is None:
            ing = Ingrediente(nombre=nombre_ing, proteina_pct=10)
            sesion.add(ing)
            sesion.flush()
        sesion.add(FormulaIngrediente(rancho_id=rancho_id, formula_id=formula.formula_id,
                                      ingrediente_id=ing.ingrediente_id, porcentaje=pct))
        if precio is not None:
            sesion.add(PrecioIngrediente(rancho_id=rancho_id, ingrediente_id=ing.ingrediente_id,
                                         precio_kg=precio))
    sesion.commit()
    return formula


def test_api_costo_total_del_ciclo_para_10_vientres(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _vientres_bd(sesion, dueno.rancho_id, 10)
    _entrar(cliente, 'monica@corralito.mx')

    datos = cliente.get('/api/costos').json()
    assert datos['vientres'] == 10
    assert datos['total_ciclo']['kg_ms'] == pytest.approx(6214, abs=1)
    assert datos['total_ciclo']['kg_tco'] == pytest.approx(6922, abs=1)
    assert datos['total_ciclo']['costo'] == pytest.approx(22016, abs=1)
    assert datos['proyectado']['margen'] == pytest.approx(203.81, abs=0.01)


def test_api_ingresos_utilidad_y_aviso(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _vientres_bd(sesion, dueno.rancho_id, 10)
    _venta_bd(sesion, dueno.rancho_id, 'C01', kg=45, precio=2700)   # precio capturado
    _venta_bd(sesion, dueno.rancho_id, 'C02', kg=40, precio=None)   # 40 kg x $50
    _venta_bd(sesion, dueno.rancho_id, 'C03', kg=44, precio=2000, hace_dias=400)  # fuera
    _entrar(cliente, 'monica@corralito.mx')

    datos = cliente.get('/api/costos', params={'vientres': 10}).json()
    assert {v['folio'] for v in datos['ventas']} == {'C01', 'C02'}
    assert datos['ingresos'] == pytest.approx(4700)
    costo_anual = 22015.968 * datos['dias_periodo'] / 275
    assert datos['costo_alimentacion'] == pytest.approx(costo_anual, rel=1e-4)
    assert datos['utilidad'] == pytest.approx(4700 - costo_anual, rel=1e-4)
    assert datos['solo_alimentacion'] is True
    assert 'medicinas, mano de obra, transporte' in datos['aviso']
    assert 'otros costos' in datos['pregunta_asesores']

    con_otros = cliente.get('/api/costos', params={'vientres': 10, 'otros_costos': 1000}).json()
    assert con_otros['aviso'] is None
    assert con_otros['utilidad'] == pytest.approx(datos['utilidad'] - 1000, rel=1e-6)


def test_api_usa_el_precio_de_la_formula_del_rancho(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    formula = _formula_bd(sesion, dueno.rancho_id, 'Engorda 16 %',
                          [('Maiz', 60, 6.0), ('Pasta de soya', 40, 10.0)])
    _entrar(cliente, 'monica@corralito.mx')

    datos = cliente.get('/api/costos', params={
        'vientres': 10, 'formula_engorda': str(formula.formula_id)}).json()
    engorda = next(e for e in datos['etapas'] if e['clave'] == 'engorda')
    assert engorda['precio_kg'] == pytest.approx(7.6)
    assert engorda['costo'] == pytest.approx(1500.38 * 7.6, rel=1e-4)
    fuentes = {c['clave']: c['fuente'] for c in datos['precios_por_categoria']}
    assert fuentes['engorda'] == 'formula' and fuentes['vacia'] == 'referencia'


def test_api_nunca_mezcla_ranchos(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    vecino = _productor(sesion, 'vecino@corralito.mx', 'Rancho Vecino')
    _vientres_bd(sesion, dueno.rancho_id, 10)
    _venta_bd(sesion, dueno.rancho_id, 'C01', kg=45, precio=2700)
    formula_ajena = _formula_bd(sesion, dueno.rancho_id, 'Formula de Monica',
                                [('Maiz', 100, 99.0)])
    _entrar(cliente, 'vecino@corralito.mx')

    datos = cliente.get('/api/costos', params={
        'formula_engorda': str(formula_ajena.formula_id)}).json()
    assert datos['vientres'] == 0
    assert datos['ventas'] == [] and datos['ingresos'] == 0
    engorda = next(c for c in datos['precios_por_categoria'] if c['clave'] == 'engorda')
    assert engorda['fuente'] == 'referencia' and engorda['precio_kg'] == 6.5
    assert vecino.rancho_id != dueno.rancho_id


def test_api_filtro_invalido_regresa_422(cliente_y_db):
    cliente, sesion = cliente_y_db
    _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _entrar(cliente, 'monica@corralito.mx')
    assert cliente.get('/api/costos', params={'desde': 'ayer'}).status_code == 422
    assert cliente.get('/api/costos', params={'vientres': -3}).status_code == 422


def test_pantalla_muestra_aviso_utilidad_y_pregunta(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _vientres_bd(sesion, dueno.rancho_id, 10)
    _venta_bd(sesion, dueno.rancho_id, 'C01', kg=45, precio=2700)
    _entrar(cliente, 'monica@corralito.mx')

    resp = cliente.get('/costos')
    assert resp.status_code == 200
    html = resp.text
    assert 'data-aviso="solo-alimentacion"' in html
    assert 'medicinas, mano de obra, transporte' in html
    assert 'data-venta="C01"' in html
    assert '$22,015.97' in html  # costo total del ciclo de 10 vientres
    assert 'data-pregunta="asesores"' in html


def test_pantalla_sin_aviso_cuando_hay_otros_costos(cliente_y_db):
    cliente, sesion = cliente_y_db
    _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _entrar(cliente, 'monica@corralito.mx')
    html = cliente.get('/costos', params={'otros_costos': '1500'}).text
    assert 'data-aviso="solo-alimentacion"' not in html
    assert 'data-costos="otros"' in html


def test_pantalla_con_filtro_mal_escrito_avisa_y_no_truena(cliente_y_db):
    cliente, sesion = cliente_y_db
    _productor(sesion, 'monica@corralito.mx', 'Rancho Monica')
    _entrar(cliente, 'monica@corralito.mx')
    resp = cliente.get('/costos', params={'hasta': '2026-13-40'})
    assert resp.status_code == 200
    assert 'Revisa los filtros' in resp.text


def test_costos_requiere_sesion(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = cliente.get('/costos', follow_redirects=False)
    assert resp.status_code in (303, 401, 307)
