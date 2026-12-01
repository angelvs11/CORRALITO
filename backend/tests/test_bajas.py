"""Pruebas de bajas sin borrado fisico y % de mortalidad al nacimiento (IND-03)."""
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
from app.models.nacimiento import Nacimiento
from app.models.rancho import Rancho
from app.services.auth_service import registrar_usuario
from app.services.bajas_service import (
    ErrorBaja,
    asegurar_catalogo_motivos,
    mortalidad_al_nacimiento,
    registrar_baja,
)

HOY = date.today()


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


def _productor(cliente, sesion, correo='samuel@corralito.mx', rancho='Rancho La Esperanza'):
    """Registra un productor con su rancho e inicia sesion."""
    usuario = registrar_usuario(
        sesion, nombre='Samuel', correo=correo, contrasena='Password123!',
        rol='productor', nombre_rancho=rancho)
    cliente.post('/api/auth/login', json={'correo': correo, 'contrasena': 'Password123!'})
    return usuario


def _animal(sesion, rancho_id, folio, sexo='hembra', dias=400, madre=None, nacimiento=None):
    """Crea un animal activo directo en la BD."""
    animal = Animal(
        rancho_id=rancho_id, folio=folio, sexo=sexo,
        fecha_nacimiento=HOY - timedelta(days=dias),
        madre_id=madre.animal_id if madre else None,
        nacimiento_id=nacimiento.nacimiento_id if nacimiento else None,
        motivo_ingreso='nacimiento')
    sesion.add(animal)
    sesion.commit()
    return animal


def _motivo(sesion, nombre):
    """UUID (texto) de un motivo del catalogo."""
    return str(next(m.motivo_baja_id for m in asegurar_catalogo_motivos(sesion) if m.nombre == nombre))


def test_baja_saca_del_inventario_pero_queda_en_historial_y_ficha_de_madre(cliente_y_db):
    """Criterio: un animal dado de baja no aparece en el inventario pero si en su
    historial y en la ficha de su madre."""
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    madre = _animal(sesion, dueno.rancho_id, '0142')
    cria = _animal(sesion, dueno.rancho_id, '0301', sexo='macho', dias=10, madre=madre)

    resp = cliente.post('/bajas/nueva', data={
        'animal_id': str(cria.animal_id), 'tipo': 'muerto',
        'fecha': (HOY - timedelta(days=2)).isoformat(),
        'motivo_baja_id': _motivo(sesion, 'Enfermedad'), 'detalle': 'Neumonia',
    }, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == f'/animales/{cria.animal_id}'

    # Nunca se borra: sigue en la tabla con estado, fecha y motivo de baja
    sesion.expire_all()
    guardada = sesion.get(Animal, cria.animal_id)
    assert guardada is not None
    assert guardada.estado == 'muerto'
    assert guardada.fecha_baja == HOY - timedelta(days=2)
    assert guardada.motivo_baja_id is not None
    assert sesion.query(Baja).filter(Baja.animal_id == cria.animal_id).count() == 1

    # No aparece en el inventario (HTML ni API)
    assert 'Folio 0301' not in cliente.get('/animales').text
    folios_api = [a['folio'] for a in cliente.get('/api/animales').json()]
    assert '0301' not in folios_api and '0142' in folios_api

    # Si aparece en su historial (su ficha)
    ficha = cliente.get(f'/animales/{cria.animal_id}')
    assert ficha.status_code == 200
    assert 'Historial de bajas' in ficha.text
    assert 'Enfermedad' in ficha.text and 'Neumonia' in ficha.text
    assert 'Dar de baja' not in ficha.text

    # Y en la ficha de su madre, contada como muerte antes del destete
    ficha_madre = cliente.get(f'/animales/{madre.animal_id}')
    assert 'Crias de esta madre' in ficha_madre.text
    assert 'Folio 0301' in ficha_madre.text
    assert 'Baja: Muerte' in ficha_madre.text


def test_no_se_puede_dar_de_baja_dos_veces_ni_con_datos_invalidos(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    animal = _animal(sesion, dueno.rancho_id, '0010')
    motivo = _motivo(sesion, 'Venta')

    with pytest.raises(ErrorBaja):  # fecha futura
        registrar_baja(sesion, dueno.rancho_id, animal.animal_id, 'vendido',
                       HOY + timedelta(days=1), motivo_baja_id=motivo)
    with pytest.raises(ErrorBaja):  # sin causa
        registrar_baja(sesion, dueno.rancho_id, animal.animal_id, 'vendido', HOY, None)
    with pytest.raises(ErrorBaja):  # tipo invalido
        registrar_baja(sesion, dueno.rancho_id, animal.animal_id, 'perdido', HOY, None)

    ok = cliente.post('/api/bajas', json={
        'animal_id': str(animal.animal_id), 'tipo': 'vendido', 'fecha': HOY.isoformat(),
        'motivo_baja_id': motivo, 'precio': 3500, 'comprador': 'Engorda Los Altos'})
    assert ok.status_code == 201
    assert ok.json()['tipo'] == 'vendido' and ok.json()['precio'] == 3500

    otra = cliente.post('/api/bajas', json={
        'animal_id': str(animal.animal_id), 'tipo': 'muerto', 'fecha': HOY.isoformat(),
        'motivo_baja_id': motivo})
    assert otra.status_code == 400

    # Formulario HTML muestra el error sin redirigir
    form = cliente.post('/bajas/nueva', data={'animal_id': str(animal.animal_id), 'tipo': 'muerto',
                                             'fecha': HOY.isoformat(), 'motivo_baja_id': motivo})
    assert form.status_code == 400
    assert 'ya fue dado de baja' in form.text


def test_vista_bajas_filtra_por_tipo_y_fecha(cliente_y_db):
    """Criterio: vista "Bajas" con filtro por tipo y fecha."""
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    datos = [('0001', 'muerto', 40, 'Muerte natural'), ('0002', 'vendido', 5, 'Venta'),
             ('0003', 'desecho', 3, 'Desecho por edad')]
    for folio, tipo, hace, motivo in datos:
        animal = _animal(sesion, dueno.rancho_id, folio)
        registrar_baja(sesion, dueno.rancho_id, animal.animal_id, tipo,
                       HOY - timedelta(days=hace), _motivo_uuid(sesion, motivo))

    todas = cliente.get('/bajas')
    assert todas.status_code == 200
    assert all(f'Folio {f}' in todas.text for f, *_ in datos)

    solo_ventas = cliente.get('/bajas?tipo=vendido')
    assert 'Folio 0002' in solo_ventas.text
    assert 'Folio 0001' not in solo_ventas.text and 'Folio 0003' not in solo_ventas.text

    recientes = cliente.get(f'/bajas?desde={(HOY - timedelta(days=10)).isoformat()}')
    assert 'Folio 0001' not in recientes.text
    assert 'Folio 0002' in recientes.text and 'Folio 0003' in recientes.text

    api = cliente.get('/api/bajas', params={'tipo': 'desecho'}).json()
    assert [b['folio'] for b in api] == ['0003']
    assert api[0]['causa'] == 'Desecho por edad'


def _motivo_uuid(sesion, nombre):
    """UUID de un motivo del catalogo."""
    return next(m.motivo_baja_id for m in asegurar_catalogo_motivos(sesion) if m.nombre == nombre)


def _parto(sesion, rancho_id, madre, nacidas, vivas, dias=30):
    """Registra un parto directo en la BD."""
    parto = Nacimiento(rancho_id=rancho_id, madre_id=madre.animal_id, crias_nacidas=nacidas,
                       crias_vivas=vivas, fecha_parto=HOY - timedelta(days=dias))
    sesion.add(parto)
    sesion.commit()
    return parto


def test_mortalidad_al_nacimiento_y_alerta_arriba_de_3_por_ciento(cliente_y_db):
    """Criterio: alerta visible cuando la mortalidad pasa del 3 %."""
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    rancho = sesion.get(Rancho, dueno.rancho_id)

    # 20 madres con parto sencillo: 20 crias nacidas vivas, sin bajas -> 0 %
    crias = []
    for i in range(20):
        madre = _animal(sesion, rancho.rancho_id, f'M{i:02d}')
        parto = _parto(sesion, rancho.rancho_id, madre, nacidas=1, vivas=1)
        crias.append(_animal(sesion, rancho.rancho_id, f'C{i:02d}', dias=30, madre=madre, nacimiento=parto))

    sin_alerta = mortalidad_al_nacimiento(sesion, rancho)
    assert sin_alerta['crias_nacidas'] == 20
    assert sin_alerta['porcentaje'] == 0.0 and sin_alerta['alerta'] is False
    assert 'data-alerta="mortalidad"' not in cliente.get('/bajas').text

    # Muere 1 de 20 antes del destete -> 5 % -> alerta
    registrar_baja(sesion, rancho.rancho_id, crias[0].animal_id, 'muerto',
                   HOY - timedelta(days=25), _motivo_uuid(sesion, 'Enfermedad'))
    con_alerta = mortalidad_al_nacimiento(sesion, rancho)
    assert con_alerta['crias_muertas'] == 1
    assert con_alerta['porcentaje'] == 5.0 and con_alerta['alerta'] is True

    vista = cliente.get('/bajas')
    assert 'data-alerta="mortalidad"' in vista.text
    assert '5.0 %' in vista.text
    api = cliente.get('/api/bajas/mortalidad').json()
    assert api['alerta'] is True and api['meta_porcentaje'] == 3.0


def test_mortalidad_cuenta_nacidos_muertos_y_respeta_meta(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    rancho = sesion.get(Rancho, dueno.rancho_id)
    # 50 crias en partos, 1 nacida muerta -> 2 % (dentro de la meta, sin alerta)
    for i in range(25):
        madre = _animal(sesion, rancho.rancho_id, f'M{i:02d}')
        _parto(sesion, rancho.rancho_id, madre, nacidas=2, vivas=1 if i == 0 else 2)
    resultado = mortalidad_al_nacimiento(sesion, rancho)
    assert resultado['crias_nacidas'] == 50
    assert resultado['crias_muertas'] == 1
    assert resultado['porcentaje'] == 2.0 and resultado['alerta'] is False

    # Venta o desecho no cuentan como mortalidad; tampoco partos de hace mas de un anio
    madre_vieja = _animal(sesion, rancho.rancho_id, 'VIEJA')
    _parto(sesion, rancho.rancho_id, madre_vieja, nacidas=1, vivas=0, dias=500)
    assert mortalidad_al_nacimiento(sesion, rancho)['crias_muertas'] == 1


def test_otro_rancho_no_ve_ni_da_de_baja_animales_ajenos(cliente_y_db):
    cliente, sesion = cliente_y_db
    otro = registrar_usuario(sesion, nombre='Otro', correo='otro@rancho.mx',
                             contrasena='Password123!', rol='productor', nombre_rancho='Rancho Ajeno')
    ajeno = _animal(sesion, otro.rancho_id, '0999')
    registrar_baja(sesion, otro.rancho_id, ajeno.animal_id, 'muerto', HOY,
                   _motivo_uuid(sesion, 'Accidente'))

    _productor(cliente, sesion)
    assert 'Folio 0999' not in cliente.get('/bajas').text
    assert cliente.get('/api/bajas').json() == []

    vivo_ajeno = _animal(sesion, otro.rancho_id, '0998')
    resp = cliente.post('/api/bajas', json={
        'animal_id': str(vivo_ajeno.animal_id), 'tipo': 'muerto', 'fecha': HOY.isoformat(),
        'motivo_baja_id': _motivo(sesion, 'Accidente')})
    assert resp.status_code == 400
