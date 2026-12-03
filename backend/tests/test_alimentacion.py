"""Pruebas de alimentacion: catalogo (ALI-01), formulas por etapa (ALI-02) y
simulador de sustitucion (ALI-03)."""
from decimal import Decimal

import pytest
from conftest import entrar, otro_productor

from app.models.formula import ETAPAS_ALIMENTICIAS
from app.services.alimentacion import (
    FORMULAS_BASE,
    INGREDIENTES_BASE,
    uuid_ingrediente,
)

PROTEINA = {nombre: Decimal(str(p)) for nombre, p, _ in INGREDIENTES_BASE}


def _id(nombre):
    return str(uuid_ingrediente(nombre))


def _formula(cliente, etapa):
    formulas = cliente.get('/api/formulas').json()
    return next(f for f in formulas if f['etapa'] == etapa)


def _poner_precios(cliente, precios):
    for nombre, precio in precios.items():
        r = cliente.put(f'/api/ingredientes/{_id(nombre)}/precio', json={'precio_kg': precio})
        assert r.status_code == 200, r.text


# --- ALI-01 ---


def test_catalogo_requiere_sesion(entorno):
    cliente, _, _ = entorno
    assert cliente.get('/api/ingredientes').status_code == 401


def test_catalogo_trae_granos_y_forrajes_con_proteina_fija(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    catalogo = cliente.get('/api/ingredientes').json()
    assert len(catalogo) == len(INGREDIENTES_BASE)
    por_nombre = {i['nombre']: i for i in catalogo}
    assert por_nombre['Pasta de soya']['proteina_pct'] == 46.0
    assert por_nombre['Heno de alfalfa']['tipo'] == 'forraje'
    assert por_nombre['Maíz amarillo grano']['tipo'] == 'grano'
    assert all(i['precio_kg'] is None for i in catalogo)

    granos = cliente.get('/api/ingredientes', params={'tipo': 'grano'}).json()
    assert granos and all(i['tipo'] == 'grano' for i in granos)


def test_productor_edita_precio_y_proteina_no_cambia(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    r = cliente.put(f'/api/ingredientes/{_id("Sorgo grano")}/precio', json={'precio_kg': 5.75})
    assert r.status_code == 200
    assert r.json()['precio_kg'] == 5.75
    # Actualizar (no duplica)
    cliente.put(f'/api/ingredientes/{_id("Sorgo grano")}/precio', json={'precio_kg': 6})
    sorgo = next(i for i in cliente.get('/api/ingredientes').json() if i['nombre'] == 'Sorgo grano')
    assert sorgo['precio_kg'] == 6.0
    assert sorgo['proteina_pct'] == 10.0


@pytest.mark.parametrize('precio', [-1, 'abc'])
def test_precio_invalido_se_rechaza(entorno, precio):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    r = cliente.put(f'/api/ingredientes/{_id("Sorgo grano")}/precio', json={'precio_kg': precio})
    assert r.status_code == 422


@pytest.mark.parametrize('rol', ['trabajador', 'tecnico', 'asociacion'])
def test_solo_el_productor_edita_precios(entorno, rol):
    cliente, _, _ = entorno
    entrar(cliente, rol)
    r = cliente.put(f'/api/ingredientes/{_id("Sorgo grano")}/precio', json={'precio_kg': 5})
    assert r.status_code == 403


def test_precio_de_un_rancho_no_lo_ve_otro(entorno):
    cliente, sesion, _ = entorno
    entrar(cliente, 'productor')
    cliente.put(f'/api/ingredientes/{_id("Sorgo grano")}/precio', json={'precio_kg': 5})
    otro_productor(cliente, sesion)
    sorgo = next(i for i in cliente.get('/api/ingredientes').json() if i['nombre'] == 'Sorgo grano')
    assert sorgo['precio_kg'] is None


def test_precio_de_ingrediente_inexistente(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    r = cliente.put('/api/ingredientes/00000000-0000-0000-0000-000000000000/precio', json={'precio_kg': 5})
    assert r.status_code == 400


# --- ALI-02 ---


@pytest.mark.parametrize('etapa', ETAPAS_ALIMENTICIAS)
def test_formulas_base_suman_100_y_cumplen_proteina(etapa):
    base = FORMULAS_BASE[etapa]
    assert sum(base['composicion'].values()) == 100
    proteina = sum(Decimal(pct) * PROTEINA[n] for n, pct in base['composicion'].items()) / 100
    assert abs(proteina - Decimal(str(base['proteina_objetivo']))) <= 1


def test_rancho_tiene_las_5_formulas(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    formulas = cliente.get('/api/formulas').json()
    assert [f['etapa'] for f in formulas] == list(ETAPAS_ALIMENTICIAS)
    for f in formulas:
        assert f['suma_porcentajes'] == 100
        assert f['cumple_objetivo'] is True
        assert f['costo_kg'] is None  # aun no hay precios
    # Llamar otra vez no duplica
    assert len(cliente.get('/api/formulas').json()) == 5


def test_costo_por_kg_de_la_formula(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    composicion = FORMULAS_BASE['lactancia']['composicion']
    precios = {n: 2 + i for i, n in enumerate(composicion)}
    _poner_precios(cliente, precios)
    lactancia = _formula(cliente, 'lactancia')
    esperado = sum(Decimal(composicion[n]) * Decimal(p) for n, p in precios.items()) / 100
    assert lactancia['costo_kg'] == float(esperado)
    assert lactancia['ingredientes_sin_precio'] == []


def test_guardar_composicion_valida_suma_100(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    formula = _formula(cliente, 'mantenimiento')
    url = f"/api/formulas/{formula['formula_id']}/ingredientes"
    mala = {'ingredientes': [{'ingrediente_id': _id('Rastrojo de maíz'), 'porcentaje': 60},
                             {'ingrediente_id': _id('Heno de alfalfa'), 'porcentaje': 30}]}
    r = cliente.put(url, json=mala)
    assert r.status_code == 400
    assert 'sumar 100' in r.json()['detail']

    buena = {'ingredientes': [{'ingrediente_id': _id('Rastrojo de maíz'), 'porcentaje': 50},
                              {'ingrediente_id': _id('Heno de alfalfa'), 'porcentaje': 50}]}
    r = cliente.put(url, json=buena)
    assert r.status_code == 200
    assert r.json()['proteina_pct'] == 10.75  # (50*4.5 + 50*17) / 100
    assert len(r.json()['ingredientes']) == 2


def test_trabajador_no_edita_formulas(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'trabajador')
    formula = _formula(cliente, 'mantenimiento')
    r = cliente.put(f"/api/formulas/{formula['formula_id']}/ingredientes",
                    json={'ingredientes': [{'ingrediente_id': _id('Heno de alfalfa'), 'porcentaje': 100}]})
    assert r.status_code == 403


def test_formula_de_otro_rancho_da_404(entorno):
    cliente, sesion, _ = entorno
    entrar(cliente, 'productor')
    formula = _formula(cliente, 'engorda')
    otro_productor(cliente, sesion)
    assert cliente.get(f"/api/formulas/{formula['formula_id']}").status_code == 404


def test_tecnico_ve_las_formulas_del_rancho_de_su_asociacion(entorno):
    cliente, _, usuarios = entorno
    entrar(cliente, 'tecnico')
    formulas = cliente.get('/api/formulas').json()
    assert {f['rancho_id'] for f in formulas} == {str(usuarios['productor'].rancho_id)}


# --- ALI-03 ---


def test_simular_sustitucion_proteina_y_costo(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    _poner_precios(cliente, {n: 5 for n in FORMULAS_BASE['lactancia']['composicion']})
    _poner_precios(cliente, {'Harinolina': 4, 'Pasta de soya': 9})
    lactancia = _formula(cliente, 'lactancia')

    r = cliente.post(f"/api/formulas/{lactancia['formula_id']}/simular", json={
        'ingrediente_sale_id': _id('Pasta de soya'), 'ingrediente_entra_id': _id('Harinolina')})
    assert r.status_code == 200
    sim = r.json()
    # 14 kg de soya (46 %) por harinolina (41 %): -0.7 puntos; ahorro 14 * (9-4) / 100 = 0.70 $/kg
    assert sim['diferencia_proteina'] == -0.7
    assert sim['diferencia_costo_kg'] == -0.7
    assert sim['despues']['suma_porcentajes'] == 100
    nombres = {i['nombre'] for i in sim['despues']['ingredientes']}
    assert 'Harinolina' in nombres and 'Pasta de soya' not in nombres
    assert 'Ahorras' in sim['mensaje']
    # Simular no guarda
    assert _formula(cliente, 'lactancia')['proteina_pct'] == lactancia['proteina_pct']


def test_simular_sustitucion_parcial_y_guardar(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    engorda = _formula(cliente, 'engorda')
    r = cliente.post(f"/api/formulas/{engorda['formula_id']}/simular", json={
        'ingrediente_sale_id': _id('Maíz amarillo grano'), 'ingrediente_entra_id': _id('Sorgo grano'),
        'porcentaje_sustituido': 50, 'guardar': True})
    assert r.status_code == 200
    assert r.json()['kg_sustituidos_por_100kg'] == 26.5
    guardada = {i['nombre']: i['porcentaje'] for i in _formula(cliente, 'engorda')['ingredientes']}
    assert guardada['Maíz amarillo grano'] == 26.5
    assert guardada['Sorgo grano'] == 36.5  # 10 que ya tenia + 26.5
    assert sum(guardada.values()) == 100


def test_simulacion_avisa_si_sale_del_objetivo(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    crecimiento = _formula(cliente, 'crecimiento')
    sim = cliente.post(f"/api/formulas/{crecimiento['formula_id']}/simular", json={
        'ingrediente_sale_id': _id('Pasta de soya'), 'ingrediente_entra_id': _id('Rastrojo de maíz')}).json()
    assert sim['cumple_objetivo'] is False
    assert 'fuera del objetivo' in sim['mensaje']
    assert 'Captura el precio' in sim['mensaje']


def test_simulacion_invalida(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    f = _formula(cliente, 'engorda')
    url = f"/api/formulas/{f['formula_id']}/simular"
    # Ingrediente que no esta en la formula
    r = cliente.post(url, json={'ingrediente_sale_id': _id('Harinolina'), 'ingrediente_entra_id': _id('Sorgo grano')})
    assert r.status_code == 400
    # Mismo ingrediente
    r = cliente.post(url, json={'ingrediente_sale_id': _id('Sorgo grano'), 'ingrediente_entra_id': _id('Sorgo grano')})
    assert r.status_code == 400


def test_trabajador_simula_pero_no_guarda(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'trabajador')
    f = _formula(cliente, 'engorda')
    cuerpo = {'ingrediente_sale_id': _id('Sorgo grano'), 'ingrediente_entra_id': _id('Cebada grano')}
    url = f"/api/formulas/{f['formula_id']}/simular"
    assert cliente.post(url, json=cuerpo).status_code == 200
    assert cliente.post(url, json={**cuerpo, 'guardar': True}).status_code == 403


# --- Pantallas HTML ---


def test_pantallas_de_alimentacion(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    r = cliente.get('/alimentacion')
    assert r.status_code == 200
    assert 'Ovejas en lactancia' in r.text and 'Mantenimiento' in r.text

    r = cliente.get('/alimentacion/ingredientes')
    assert r.status_code == 200
    assert 'Pasta de soya' in r.text and 'Precio por kg' in r.text

    r = cliente.post(f'/alimentacion/ingredientes/{_id("Sorgo grano")}/precio',
                     data={'precio_kg': '$6,25'}, follow_redirects=False)
    assert r.status_code == 303
    assert 'value="6.25"' in cliente.get(r.headers['location']).text

    r = cliente.post(f'/alimentacion/ingredientes/{_id("Sorgo grano")}/precio', data={'precio_kg': '-3'})
    assert r.status_code == 400


def test_pantalla_formula_y_simulador(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'productor')
    f = _formula(cliente, 'lactancia')
    r = cliente.get(f"/alimentacion/formulas/{f['formula_id']}")
    assert r.status_code == 200
    assert 'Simulador' in r.text

    datos = {'ingrediente_sale_id': _id('Pasta de soya'), 'ingrediente_entra_id': _id('Harinolina'),
             'porcentaje_sustituido': '100'}
    r = cliente.post(f"/alimentacion/formulas/{f['formula_id']}/simular", data={**datos, 'accion': 'simular'})
    assert r.status_code == 200
    assert 'Pasta de soya &rarr; Harinolina' in r.text

    r = cliente.post(f"/alimentacion/formulas/{f['formula_id']}/simular",
                     data={**datos, 'accion': 'guardar'}, follow_redirects=False)
    assert r.status_code == 303
    nombres = {i['nombre'] for i in _formula(cliente, 'lactancia')['ingredientes']}
    assert 'Harinolina' in nombres
