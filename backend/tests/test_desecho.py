"""Pruebas de la alerta "Revisar para desecho": vientres improductivos y malas madres (IND-04).

Reglas (resumen de la reunion, Modulo 5, y Excel del Mtro. Melendez):
- Edad al primer empadre: 270 dias (Parametros > Edad1Emp).
- Vientre improductivo: sin parto ni gestacion en los ultimos 12 meses.
- Mala madre: perdio todas sus crias en 2 partos (ej. Borrega 80).
"""
import re
import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.animal import Animal
from app.models.nacimiento import Nacimiento
from app.services import desecho as ds
from app.services.auth_service import registrar_usuario

HOY = date(2026, 12, 1)
RANCHO = uuid.uuid4()
OTRO_RANCHO = uuid.uuid4()


# --- Datos de ejemplo para la logica pura ---


def _hembra(folio, dias, rancho=RANCHO, estado='activo', reproductivo=None, sexo='hembra'):
    """Animal de ejemplo con la edad (dias) que se indique."""
    return SimpleNamespace(
        animal_id=uuid.uuid4(), rancho_id=rancho, folio=folio, arete=None, sexo=sexo,
        estado=estado, estado_reproductivo=reproductivo,
        fecha_nacimiento=HOY - timedelta(days=dias) if dias is not None else None,
        fecha_baja=None, madre_id=None, nacimiento_id=None)


def _parto(madre, hace_dias, nacidas, vivas, rancho=RANCHO):
    """Parto de ejemplo de la madre hace N dias."""
    return SimpleNamespace(
        nacimiento_id=uuid.uuid4(), rancho_id=rancho, madre_id=madre.animal_id,
        fecha_parto=HOY - timedelta(days=hace_dias), crias_nacidas=nacidas, crias_vivas=vivas)


def _cria(madre, parto, folio, murio_a_los_dias=None):
    """Cria ligada al parto; si murio, queda dada de baja (nunca se borra)."""
    cria = _hembra(folio, (HOY - parto.fecha_parto).days, rancho=parto.rancho_id)
    cria.madre_id, cria.nacimiento_id = madre.animal_id, parto.nacimiento_id
    if murio_a_los_dias is not None:
        cria.estado = 'muerto'
        cria.fecha_baja = parto.fecha_parto + timedelta(days=murio_a_los_dias)
    return cria


def _folios(alertas):
    return [a['folio'] for a in alertas]


# --- Vientres improductivos ---


def test_hembra_sin_parto_ni_gestacion_en_12_meses_si_sale():
    hembra = _hembra('0050', dias=900)
    parto_viejo = _parto(hembra, hace_dias=500, nacidas=2, vivas=2)
    alertas = ds.revisar_para_desecho(RANCHO, [hembra], [parto_viejo], HOY)
    assert _folios(alertas) == ['0050']
    assert alertas[0]['tipos'] == [ds.IMPRODUCTIVA]
    assert 'sin parto ni gestacion en 12 meses' in alertas[0]['motivos'][0]
    assert parto_viejo.fecha_parto.isoformat() in alertas[0]['motivos'][0]


def test_hembra_adulta_que_nunca_ha_parido_si_sale():
    hembra = _hembra('0051', dias=800)
    alertas = ds.revisar_para_desecho(RANCHO, [hembra], [], HOY)
    assert _folios(alertas) == ['0051']
    assert 'nunca ha parido' in alertas[0]['motivos'][0]


def test_hembra_que_pario_hace_menos_de_12_meses_no_sale():
    hembra = _hembra('0060', dias=900)
    parto = _parto(hembra, hace_dias=200, nacidas=2, vivas=2)
    assert ds.revisar_para_desecho(RANCHO, [hembra], [parto], HOY) == []


def test_cria_registrada_cuenta_como_parto_aunque_no_haya_nacimiento_capturado():
    """Antes de NAC-01 puede haber crias con madre pero sin registro en nacimientos."""
    hembra = _hembra('0061', dias=900)
    cria = _hembra('0400', dias=100)
    cria.madre_id = hembra.animal_id
    assert ds.revisar_para_desecho(RANCHO, [hembra, cria], [], HOY) == []


@pytest.mark.parametrize('estado', ['Gestante', 'gestante', 'Lactancia'])
def test_hembra_gestante_o_lactando_no_sale(estado):
    hembra = _hembra('0062', dias=900, reproductivo=estado)
    assert ds.revisar_para_desecho(RANCHO, [hembra], [], HOY) == []


def test_cordera_sin_edad_reproductiva_no_sale():
    cordera = _hembra('0070', dias=200)  # aun no llega a los 270 dias del primer empadre
    assert ds.revisar_para_desecho(RANCHO, [cordera], [], HOY) == []


def test_primeriza_con_menos_de_12_meses_en_edad_reproductiva_no_sale():
    primeriza = _hembra('0071', dias=ds.EDAD_PRIMER_EMPADRE_DIAS + 200)
    assert ds.revisar_para_desecho(RANCHO, [primeriza], [], HOY) == []


def test_hembra_sin_fecha_de_nacimiento_no_se_alerta():
    assert ds.revisar_para_desecho(RANCHO, [_hembra('0072', dias=None)], [], HOY) == []


def test_machos_y_hembras_dadas_de_baja_no_se_alertan():
    macho = _hembra('0080', dias=900, sexo='macho')
    vendida = _hembra('0081', dias=900, estado='vendido')
    assert ds.revisar_para_desecho(RANCHO, [macho, vendida], [], HOY) == []


# --- Malas madres ---


def _borrega_80():
    """Ejemplo del Dr. Uriel: trillizos muertos y, 6 meses despues, 2 crias muertas."""
    borrega = _hembra('80', dias=1200)
    trillizos = _parto(borrega, hace_dias=300, nacidas=3, vivas=0)  # nacieron muertos
    gemelos = _parto(borrega, hace_dias=120, nacidas=2, vivas=2)  # nacieron vivas...
    crias = [_cria(borrega, gemelos, '0801', murio_a_los_dias=5),  # ...y murieron
             _cria(borrega, gemelos, '0802', murio_a_los_dias=10)]  # antes del destete
    return borrega, [trillizos, gemelos], crias


def test_borrega_80_es_mala_madre():
    borrega, partos, crias = _borrega_80()
    alertas = ds.revisar_para_desecho(RANCHO, [borrega, *crias], partos, HOY)
    assert _folios(alertas) == ['80']
    assert alertas[0]['tipos'] == [ds.MALA_MADRE]  # pario hace 4 meses: no es improductiva
    motivo = alertas[0]['motivos'][0]
    assert 'perdio todas sus crias en 2 partos' in motivo
    assert '3 de 3 muertas' in motivo and '2 de 2 muertas' in motivo


def test_hembra_con_un_solo_parto_con_crias_muertas_no_sale():
    hembra = _hembra('0090', dias=900)
    parto_malo = _parto(hembra, hace_dias=300, nacidas=3, vivas=0)
    parto_bueno = _parto(hembra, hace_dias=100, nacidas=2, vivas=2)
    crias = [_cria(hembra, parto_bueno, '0901'), _cria(hembra, parto_bueno, '0902')]
    assert ds.revisar_para_desecho(RANCHO, [hembra, *crias], [parto_malo, parto_bueno], HOY) == []


def test_parto_donde_sobrevive_una_cria_no_cuenta_como_perdido():
    hembra = _hembra('0091', dias=900)
    p1 = _parto(hembra, hace_dias=300, nacidas=2, vivas=1)
    p2 = _parto(hembra, hace_dias=100, nacidas=2, vivas=1)
    assert ds.revisar_para_desecho(RANCHO, [hembra], [p1, p2], HOY) == []


def test_cria_muerta_despues_del_destete_no_cuenta_contra_la_madre():
    hembra = _hembra('0092', dias=900)
    p1 = _parto(hembra, hace_dias=300, nacidas=1, vivas=0)
    p2 = _parto(hembra, hace_dias=200, nacidas=1, vivas=1)
    cria = _cria(hembra, p2, '0921', murio_a_los_dias=120)  # ya destetada
    assert ds.revisar_para_desecho(RANCHO, [hembra, cria], [p1, p2], HOY) == []


def test_mala_madre_dada_de_baja_no_se_alerta():
    borrega, partos, crias = _borrega_80()
    borrega.estado = 'desecho'
    assert ds.revisar_para_desecho(RANCHO, [borrega, *crias], partos, HOY) == []


def test_puede_tener_los_dos_motivos():
    hembra = _hembra('0093', dias=1500)
    p1 = _parto(hembra, hace_dias=700, nacidas=2, vivas=0)
    p2 = _parto(hembra, hace_dias=500, nacidas=1, vivas=0)
    alertas = ds.revisar_para_desecho(RANCHO, [hembra], [p1, p2], HOY)
    assert alertas[0]['tipos'] == [ds.IMPRODUCTIVA, ds.MALA_MADRE]
    assert ds.contar_por_tipo(alertas) == {'total': 1, ds.IMPRODUCTIVA: 1, ds.MALA_MADRE: 1}


# --- Nunca mezclar ranchos (logica pura) ---


def test_nunca_mezcla_ranchos():
    mia = _hembra('0100', dias=900)
    ajena = _hembra('0101', dias=900, rancho=OTRO_RANCHO)
    # Un parto de OTRO rancho con la misma madre no la vuelve productiva en el mio
    parto_ajeno = _parto(mia, hace_dias=30, nacidas=1, vivas=1, rancho=OTRO_RANCHO)
    alertas = ds.revisar_para_desecho(RANCHO, [mia, ajena], [parto_ajeno], HOY)
    assert _folios(alertas) == ['0100']
    assert _folios(ds.revisar_para_desecho(OTRO_RANCHO, [mia, ajena], [], HOY)) == ['0101']


# --- Pantalla, API y contador de inicio (TestClient) ---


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


def _productor(sesion, correo, rancho):
    """Registra un productor con su rancho."""
    return registrar_usuario(
        sesion, nombre='Monica', correo=correo, contrasena='Password123!',
        rol='productor', nombre_rancho=rancho)


def _entrar(cliente, correo):
    cliente.post('/api/auth/login', json={'correo': correo, 'contrasena': 'Password123!'})


def _animal_bd(sesion, rancho_id, folio, dias, **extra):
    """Animal guardado en la BD con la edad indicada (respecto a hoy real)."""
    animal = Animal(rancho_id=rancho_id, folio=folio, sexo=extra.pop('sexo', 'hembra'),
                    fecha_nacimiento=date.today() - timedelta(days=dias), **extra)
    sesion.add(animal)
    sesion.commit()
    return animal


def _parto_bd(sesion, madre, hace_dias, nacidas, vivas):
    parto = Nacimiento(rancho_id=madre.rancho_id, madre_id=madre.animal_id,
                       fecha_parto=date.today() - timedelta(days=hace_dias),
                       crias_nacidas=nacidas, crias_vivas=vivas)
    sesion.add(parto)
    sesion.commit()
    return parto


def _sembrar_rancho(sesion, rancho_id):
    """Rancho de ejemplo: 1 improductiva, Borrega 80, 1 productiva y 1 cordera."""
    _animal_bd(sesion, rancho_id, '0050', dias=900)  # improductiva
    borrega = _animal_bd(sesion, rancho_id, '80', dias=1200)
    _parto_bd(sesion, borrega, hace_dias=300, nacidas=3, vivas=0)  # trillizos muertos
    gemelos = _parto_bd(sesion, borrega, hace_dias=120, nacidas=2, vivas=2)
    for folio in ('0801', '0802'):  # nacieron vivas y se dieron de baja por muerte
        _animal_bd(sesion, rancho_id, folio, dias=120, madre_id=borrega.animal_id,
                   nacimiento_id=gemelos.nacimiento_id, estado='muerto',
                   fecha_baja=date.today() - timedelta(days=115))
    productiva = _animal_bd(sesion, rancho_id, '0060', dias=900)
    _parto_bd(sesion, productiva, hace_dias=200, nacidas=2, vivas=2)
    _animal_bd(sesion, rancho_id, '0070', dias=200)  # cordera


def test_pantalla_revisar_para_desecho_con_motivo(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Corralito')
    _sembrar_rancho(sesion, dueno.rancho_id)
    _entrar(cliente, 'monica@corralito.mx')

    resp = cliente.get('/desecho')
    assert resp.status_code == 200
    assert 'Revisar para desecho' in resp.text
    assert 'data-desecho="0050"' in resp.text and 'data-desecho="80"' in resp.text
    assert 'data-desecho="0060"' not in resp.text and 'data-desecho="0070"' not in resp.text
    assert 'Vientre improductivo' in resp.text and 'Mala madre' in resp.text


def test_api_desecho_regresa_lista_y_totales(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Corralito')
    _sembrar_rancho(sesion, dueno.rancho_id)
    _entrar(cliente, 'monica@corralito.mx')

    datos = cliente.get('/api/desecho').json()
    assert datos['total'] == 2
    assert datos['improductiva'] == 1 and datos['mala_madre'] == 1
    assert [h['folio'] for h in datos['hembras']] == ['0050', '80']
    assert all(h['motivos'] for h in datos['hembras'])


def test_contador_en_pantalla_de_inicio(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Corralito')
    _sembrar_rancho(sesion, dueno.rancho_id)
    _entrar(cliente, 'monica@corralito.mx')

    inicio = cliente.get('/')
    assert inicio.status_code == 200
    assert 'data-contador="desecho"' in inicio.text
    assert 'Revisar para desecho' in inicio.text
    assert re.search(r'data-contador="desecho">\s*<strong>2</strong>', inicio.text)


def test_api_desecho_nunca_mezcla_ranchos(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(sesion, 'monica@corralito.mx', 'Rancho Corralito')
    vecino = _productor(sesion, 'vecino@corralito.mx', 'Rancho Vecino')
    _sembrar_rancho(sesion, dueno.rancho_id)
    _animal_bd(sesion, vecino.rancho_id, '9999', dias=900)  # improductiva del vecino

    _entrar(cliente, 'vecino@corralito.mx')
    datos = cliente.get('/api/desecho').json()
    assert [h['folio'] for h in datos['hembras']] == ['9999']
    assert 'data-desecho="80"' not in cliente.get('/desecho').text

    _entrar(cliente, 'monica@corralito.mx')
    folios = [h['folio'] for h in cliente.get('/api/desecho').json()['hembras']]
    assert '9999' not in folios and folios == ['0050', '80']


def test_desecho_pide_sesion(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = cliente.get('/desecho', follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == '/auth/login'
