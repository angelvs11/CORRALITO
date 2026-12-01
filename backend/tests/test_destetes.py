"""Pruebas de destete (DES-01): alerta a los 75 dias y cambio automatico de
estado y dieta de la madre."""
from datetime import date, timedelta

import pytest
from conftest import crear_animal, entrar, otro_productor

from app.models import Animal, Nacimiento
from app.services.alimentacion import etapa_alimenticia
from app.services.fechas import hoy_mx


def _parto(sesion, rancho_id, folio, dias_atras, estado_reproductivo='lactancia', **campos):
    """Crea madre en lactancia + parto de hace `dias_atras` dias."""
    madre = crear_animal(sesion, rancho_id, folio, estado_reproductivo=estado_reproductivo)
    nac = Nacimiento(rancho_id=rancho_id, madre_id=madre.animal_id,
                     fecha_parto=hoy_mx() - timedelta(days=dias_atras), crias_nacidas=2, crias_vivas=2,
                     **campos)
    sesion.add(nac)
    sesion.commit()
    return madre, nac


@pytest.fixture()
def rancho_con_partos(entorno):
    """Partos de hace 80, 75, 70, 60 dias y uno ya destetado."""
    cliente, sesion, usuarios = entorno
    rid = usuarios['productor'].rancho_id
    partos = {d: _parto(sesion, rid, f'M{d}', d) for d in (80, 75, 70, 60)}
    _parto(sesion, rid, 'M90', 90, estado_reproductivo='mantenimiento',
           fecha_destete=hoy_mx() - timedelta(days=15))
    return cliente, sesion, usuarios, partos


def test_alertas_a_los_75_dias(rancho_con_partos):
    cliente, _, _, _ = rancho_con_partos
    entrar(cliente, 'productor')
    datos = cliente.get('/api/destetes/alertas').json()
    assert datos['dias_destete'] == 75
    por_folio = {a['madre_folio']: a for a in datos['alertas']}
    assert set(por_folio) == {'M80', 'M75', 'M70'}  # M60 aun lejos, M90 ya destetado
    assert por_folio['M80']['estado_alerta'] == 'vencido' and por_folio['M80']['dias_restantes'] == -5
    assert por_folio['M75']['estado_alerta'] == 'hoy'
    assert por_folio['M70']['estado_alerta'] == 'proximo' and por_folio['M70']['dias_restantes'] == 5
    assert por_folio['M75']['fecha_destete_programada'] == hoy_mx().isoformat()
    # Ordenadas de la mas atrasada a la mas lejana
    assert [a['madre_folio'] for a in datos['alertas']] == ['M80', 'M75', 'M70']


def test_dias_de_destete_configurable_por_rancho(rancho_con_partos):
    cliente, sesion, usuarios, _ = rancho_con_partos
    usuarios['productor'].rancho.dias_destete = 60
    sesion.commit()
    entrar(cliente, 'productor')
    folios = {a['madre_folio'] for a in cliente.get('/api/destetes/alertas').json()['alertas']}
    assert folios == {'M80', 'M75', 'M70', 'M60'}


def test_madre_dada_de_baja_no_genera_alerta(rancho_con_partos):
    cliente, sesion, _, partos = rancho_con_partos
    madre, _ = partos[80]
    madre.estado = 'vendido'
    sesion.commit()
    entrar(cliente, 'productor')
    folios = {a['madre_folio'] for a in cliente.get('/api/destetes/alertas').json()['alertas']}
    assert 'M80' not in folios


def test_confirmar_destete_cambia_estado_y_dieta_de_la_madre(rancho_con_partos):
    cliente, sesion, _, partos = rancho_con_partos
    madre, nac = partos[75]
    entrar(cliente, 'trabajador')
    cliente.get('/api/formulas')  # crea las formulas del rancho
    r = cliente.post(f'/api/destetes/{nac.nacimiento_id}/confirmar', json={})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res['estado_reproductivo_anterior'] == 'lactancia'
    assert res['estado_reproductivo_nuevo'] == 'mantenimiento'
    assert res['dieta_anterior'] == 'Ovejas en lactancia'
    assert res['dieta_nueva'] == 'Mantenimiento'
    assert res['fecha_destete'] == hoy_mx().isoformat()

    sesion.expire_all()
    assert sesion.get(Animal, madre.animal_id).estado_reproductivo == 'mantenimiento'
    assert sesion.get(Nacimiento, nac.nacimiento_id).fecha_destete == hoy_mx()
    folios = {a['madre_folio'] for a in cliente.get('/api/destetes/alertas').json()['alertas']}
    assert 'M75' not in folios


def test_confirmar_con_fecha_y_sin_cuerpo(rancho_con_partos):
    cliente, _, _, partos = rancho_con_partos
    entrar(cliente, 'productor')
    fecha = (hoy_mx() - timedelta(days=2)).isoformat()
    r = cliente.post(f'/api/destetes/{partos[80][1].nacimiento_id}/confirmar', json={'fecha': fecha})
    assert r.status_code == 200 and r.json()['fecha_destete'] == fecha
    r = cliente.post(f'/api/destetes/{partos[70][1].nacimiento_id}/confirmar')
    assert r.status_code == 200


def test_madre_gestante_no_cambia_de_estado(entorno):
    cliente, sesion, usuarios = entorno
    _, nac = _parto(sesion, usuarios['productor'].rancho_id, 'G1', 76, estado_reproductivo='gestante')
    entrar(cliente, 'productor')
    res = cliente.post(f'/api/destetes/{nac.nacimiento_id}/confirmar').json()
    assert res['madre_cambio_estado'] is False
    assert res['estado_reproductivo_nuevo'] == 'gestante'


@pytest.mark.parametrize('caso', ['doble', 'futura', 'antes_del_parto'])
def test_destete_invalido(rancho_con_partos, caso):
    cliente, _, _, partos = rancho_con_partos
    nac = partos[75][1]
    entrar(cliente, 'productor')
    url = f'/api/destetes/{nac.nacimiento_id}/confirmar'
    if caso == 'doble':
        assert cliente.post(url).status_code == 200
        cuerpo = {}
    elif caso == 'futura':
        cuerpo = {'fecha': (hoy_mx() + timedelta(days=1)).isoformat()}
    else:
        cuerpo = {'fecha': nac.fecha_parto.isoformat()}
    r = cliente.post(url, json=cuerpo)
    assert r.status_code == 400


def test_asociacion_no_confirma_destetes(rancho_con_partos):
    cliente, _, _, partos = rancho_con_partos
    entrar(cliente, 'asociacion')
    assert cliente.get('/api/destetes/alertas').status_code == 200  # si consulta
    r = cliente.post(f'/api/destetes/{partos[75][1].nacimiento_id}/confirmar')
    assert r.status_code == 403


def test_otro_rancho_no_ve_ni_confirma(rancho_con_partos):
    cliente, sesion, _, partos = rancho_con_partos
    otro_productor(cliente, sesion)
    assert cliente.get('/api/destetes/alertas').json()['alertas'] == []
    r = cliente.post(f'/api/destetes/{partos[75][1].nacimiento_id}/confirmar')
    assert r.status_code == 404


def test_pantalla_de_destetes(rancho_con_partos):
    cliente, _, _, partos = rancho_con_partos
    entrar(cliente, 'productor')
    r = cliente.get('/destetes')
    assert r.status_code == 200
    assert 'M80' in r.text and 'Atrasado 5 d' in r.text and 'Confirmar destete' in r.text

    r = cliente.post(f'/destetes/{partos[75][1].nacimiento_id}/confirmar', data={'fecha': hoy_mx().isoformat()})
    assert r.status_code == 200
    assert 'Mantenimiento' in r.text and 'confirmado' in r.text

    r = cliente.post(f'/destetes/{partos[70][1].nacimiento_id}/confirmar', data={'fecha': 'mal'})
    assert r.status_code == 400


def test_etapa_alimenticia():
    hoy = date(2026, 12, 1)
    assert etapa_alimenticia(Animal(sexo='hembra', estado_reproductivo='lactancia'), hoy) == 'lactancia'
    assert etapa_alimenticia(Animal(sexo='hembra', estado_reproductivo='mantenimiento'), hoy) == 'mantenimiento'
    assert etapa_alimenticia(Animal(sexo='macho', etapa='engorda'), hoy) == 'engorda'
    assert etapa_alimenticia(Animal(sexo='macho', fecha_nacimiento=date(2026, 10, 1)), hoy) == 'crecimiento'
    assert etapa_alimenticia(Animal(sexo='hembra', fecha_nacimiento=date(2026, 5, 1)), hoy) == 'desarrollo'
    assert etapa_alimenticia(Animal(sexo='macho', fecha_nacimiento=date(2024, 1, 1)), hoy) == 'mantenimiento'
