"""Pruebas de la cartilla sanitaria (SAN-01): vacunas, vitaminas y selenio,
desparasitacion; proximas aplicaciones y periodo de retiro."""
from datetime import timedelta

import pytest
from conftest import crear_animal, entrar, otro_productor

from app.models import EventoSanitario
from app.services.fechas import hoy_mx
from app.services.sanidad import uuid_tipo_evento

VACUNA = str(uuid_tipo_evento('Vacunación'))
DESPARASITACION = str(uuid_tipo_evento('Desparasitación'))
VITAMINAS = str(uuid_tipo_evento('Vitaminas y selenio'))


def _dias(n):
    return (hoy_mx() + timedelta(days=n)).isoformat()


@pytest.fixture()
def animales(entorno):
    """Tres animales activos en el rancho del productor semilla."""
    cliente, sesion, usuarios = entorno
    rid = usuarios['productor'].rancho_id
    lista = [crear_animal(sesion, rid, f'A{i}', arete=f'ARE-{i}') for i in range(1, 4)]
    return cliente, sesion, usuarios, lista


def _aplicar(cliente, animales, tipo=VACUNA, **extra):
    cuerpo = {'animal_ids': [str(a.animal_id) for a in animales], 'tipo_evento_sanitario_id': tipo,
              'fecha': hoy_mx().isoformat(), **extra}
    return cliente.post('/api/sanidad/eventos', json=cuerpo)


def test_tipos_de_la_cartilla(entorno):
    cliente, _, _ = entorno
    entrar(cliente, 'trabajador')
    nombres = [t['nombre'] for t in cliente.get('/api/sanidad/tipos').json()]
    for esperado in ('Vacunación', 'Desparasitación', 'Vitaminas y selenio'):
        assert esperado in nombres


def test_registrar_aplicacion_a_un_lote(animales):
    cliente, sesion, _, lista = animales
    entrar(cliente, 'trabajador')
    r = _aplicar(cliente, lista[:2], producto='Bacterina clostridial', dosis='2 ml',
                 via_aplicacion='subcutanea', fecha_proxima=_dias(21))
    assert r.status_code == 201, r.text
    eventos = r.json()
    assert len(eventos) == 2
    assert {e['animal_folio'] for e in eventos} == {'A1', 'A2'}
    assert eventos[0]['tipo'] == 'Vacunación' and eventos[0]['via_aplicacion'] == 'subcutanea'
    assert sesion.query(EventoSanitario).count() == 2


def test_cartilla_del_animal(animales):
    cliente, _, _, lista = animales
    entrar(cliente, 'productor')
    _aplicar(cliente, [lista[0]], tipo=DESPARASITACION, fecha=_dias(-30), producto='Ivermectina')
    _aplicar(cliente, [lista[0]], tipo=VITAMINAS, producto='ADE + selenio', fecha_proxima=_dias(60))
    cartilla = cliente.get(f'/api/sanidad/animales/{lista[0].animal_id}/cartilla').json()
    assert cartilla['folio'] == 'A1'
    assert [e['tipo'] for e in cartilla['eventos']] == ['Vitaminas y selenio', 'Desparasitación']
    resumen = {r['tipo']: r for r in cartilla['resumen']}
    assert resumen['Desparasitación']['ultima_fecha'] == _dias(-30)
    assert resumen['Vitaminas y selenio']['fecha_proxima'] == _dias(60)
    assert resumen['Vacunación']['ultima_fecha'] is None


@pytest.mark.parametrize('extra,codigo', [
    ({'fecha': _dias(1)}, 400),                              # fecha futura
    ({'fecha_proxima': _dias(-1)}, 400),                     # refuerzo antes de aplicar
    ({'via_aplicacion': 'magica'}, 400),                     # via invalida
    ({'dias_retiro': -2}, 422),                              # retiro negativo
    ({'tipo_evento_sanitario_id': '00000000-0000-0000-0000-000000000000'}, 400),
])
def test_aplicacion_invalida(animales, extra, codigo):
    cliente, _, _, lista = animales
    entrar(cliente, 'productor')
    assert _aplicar(cliente, lista[:1], **extra).status_code == codigo


def test_no_se_aplica_a_animal_de_otro_rancho_ni_dado_de_baja(animales):
    cliente, sesion, _, lista = animales
    lista[2].estado = 'muerto'
    sesion.commit()
    entrar(cliente, 'productor')
    assert _aplicar(cliente, [lista[2]]).status_code == 400

    otro_productor(cliente, sesion)
    assert _aplicar(cliente, [lista[0]]).status_code == 400
    assert cliente.get(f'/api/sanidad/animales/{lista[0].animal_id}/cartilla').status_code == 404


def test_asociacion_consulta_pero_no_registra(animales):
    cliente, _, _, lista = animales
    entrar(cliente, 'asociacion')
    assert _aplicar(cliente, lista[:1]).status_code == 403
    assert cliente.get('/api/sanidad/proximas').status_code == 200


def test_proximas_aplicaciones(animales):
    cliente, _, _, lista = animales
    entrar(cliente, 'productor')
    _aplicar(cliente, [lista[0]], fecha=_dias(-20), fecha_proxima=_dias(-2))   # vencida
    _aplicar(cliente, [lista[1]], fecha_proxima=_dias(5))                      # proxima
    _aplicar(cliente, [lista[2]], fecha_proxima=_dias(40))                     # lejana
    # A2 ya recibio el refuerzo de desparasitacion: no debe salir
    _aplicar(cliente, [lista[1]], tipo=DESPARASITACION, fecha=_dias(-60), fecha_proxima=_dias(-30))
    _aplicar(cliente, [lista[1]], tipo=DESPARASITACION, fecha=_dias(-29))

    proximas = cliente.get('/api/sanidad/proximas').json()
    assert [(p['animal_folio'], p['estado_alerta']) for p in proximas] == [('A1', 'vencida'), ('A2', 'proxima')]
    assert proximas[1]['dias_restantes'] == 5
    assert len(cliente.get('/api/sanidad/proximas', params={'dias': 60}).json()) == 3


def test_animales_en_periodo_de_retiro(animales):
    cliente, _, _, lista = animales
    entrar(cliente, 'productor')
    _aplicar(cliente, [lista[0]], tipo=str(uuid_tipo_evento('Tratamiento')), fecha=_dias(-10), dias_retiro=30)
    _aplicar(cliente, [lista[1]], fecha=_dias(-40), dias_retiro=21)  # ya termino
    retiro = cliente.get('/api/sanidad/retiro').json()
    assert [r['animal_folio'] for r in retiro] == ['A1']
    assert retiro[0]['fin_retiro'] == _dias(20)
    cartilla = cliente.get(f'/api/sanidad/animales/{lista[0].animal_id}/cartilla').json()
    assert cartilla['en_retiro_hasta'] == _dias(20)


def test_pantallas_de_sanidad(animales):
    cliente, sesion, _, lista = animales
    entrar(cliente, 'trabajador')
    r = cliente.get('/sanidad')
    assert r.status_code == 200 and 'Registrar aplicación' in r.text and 'A1' in r.text

    r = cliente.get('/sanidad/registrar', params={'animal_id': str(lista[0].animal_id)})
    assert r.status_code == 200 and 'Vitaminas y selenio' in r.text and 'checked' in r.text

    r = cliente.post('/sanidad/registrar', data={
        'tipo_evento_sanitario_id': VITAMINAS, 'fecha': hoy_mx().isoformat(),
        'animal_ids': [str(lista[0].animal_id), str(lista[1].animal_id)],
        'producto': 'Selenio + vitamina E', 'dias_retiro': '', 'fecha_proxima': _dias(90)},
        follow_redirects=False)
    assert r.status_code == 303
    assert 'registrados=2' in r.headers['location']
    assert sesion.query(EventoSanitario).count() == 2

    r = cliente.post('/sanidad/registrar', data={'tipo_evento_sanitario_id': VITAMINAS, 'fecha': hoy_mx().isoformat()})
    assert r.status_code == 400 and 'al menos un animal' in r.text

    r = cliente.get(f'/sanidad/animales/{lista[0].animal_id}')
    assert r.status_code == 200 and 'Selenio + vitamina E' in r.text
