"""Pruebas de acceso multi-rancho y selector de rancho activo (CORE-04)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.core.security import NOMBRE_COOKIE_RANCHO_ACTIVO, hashear_contrasena
from app.main import app
from app.models.animal import Animal
from app.models.asociacion import Asociacion
from app.models.nacimiento import Nacimiento
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.models.usuario import Usuario


@pytest.fixture()
def entorno_multirancho():
    """Crea una BD SQLite en memoria con 2 asociaciones, 3 ranchos, animales, partos y pesajes."""
    engine = create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    sesion = TestingSession()

    # Asociacion A (Jalisco) con 2 ranchos afiliados
    asoc_a = Asociacion(nombre='Asociacion Ovinocultores Jalisco')
    asoc_b = Asociacion(nombre='Asociacion Ovinocultores Michoacan')
    sesion.add_all([asoc_a, asoc_b])
    sesion.flush()

    rancho_1 = Rancho(
        nombre='Rancho Alfa',
        municipio='Zapotlanejo',
        estado_geografico='Jalisco',
        propietario='Productor Alfa',
        asociacion_id=asoc_a.asociacion_id,
    )
    rancho_2 = Rancho(
        nombre='Rancho Beta',
        municipio='Zapopan',
        estado_geografico='Jalisco',
        propietario='Productor Beta',
        asociacion_id=asoc_a.asociacion_id,
    )
    rancho_otra = Rancho(
        nombre='Rancho Externo',
        municipio='Morelia',
        estado_geografico='Michoacan',
        propietario='Productor Externo',
        asociacion_id=asoc_b.asociacion_id,
    )
    sesion.add_all([rancho_1, rancho_2, rancho_otra])
    sesion.flush()

    # Datos operativos distintos en Rancho Alfa y Rancho Beta
    madre_1 = Animal(rancho_id=rancho_1.rancho_id, folio='ALFA-01', arete='1001', sexo='hembra', etapa='Adulta')
    madre_2 = Animal(rancho_id=rancho_2.rancho_id, folio='BETA-01', arete='2001', sexo='hembra', etapa='Adulta')
    sesion.add_all([madre_1, madre_2])
    sesion.flush()

    parto_1 = Nacimiento(
        rancho_id=rancho_1.rancho_id,
        madre_id=madre_1.animal_id,
        fecha_parto=date(2026, 11, 10),
        crias_nacidas=2,
        crias_vivas=2,
    )
    parto_2 = Nacimiento(
        rancho_id=rancho_2.rancho_id,
        madre_id=madre_2.animal_id,
        fecha_parto=date(2026, 11, 20),
        crias_nacidas=1,
        crias_vivas=1,
    )
    pesaje_1 = Pesaje(
        rancho_id=rancho_1.rancho_id,
        animal_id=madre_1.animal_id,
        fecha=date(2026, 11, 25),
        peso_kg=54.5,
        tipo='rutina',
    )
    pesaje_2 = Pesaje(
        rancho_id=rancho_2.rancho_id,
        animal_id=madre_2.animal_id,
        fecha=date(2026, 11, 28),
        peso_kg=62.0,
        tipo='rutina',
    )
    sesion.add_all([parto_1, parto_2, pesaje_1, pesaje_2])

    # Usuarios: productor, trabajador, asociacion y tecnico
    prod = Usuario(
        nombre='Productor Alfa',
        correo='prod@alfa.mx',
        contrasena_hash=hashear_contrasena('Clave123!'),
        rol='productor',
        rancho_id=rancho_1.rancho_id,
        asociacion_id=asoc_a.asociacion_id,
    )
    trab = Usuario(
        nombre='Trabajador Alfa',
        correo='trab@alfa.mx',
        contrasena_hash=hashear_contrasena('Clave123!'),
        rol='trabajador',
        rancho_id=rancho_1.rancho_id,
    )
    asoc_user = Usuario(
        nombre='Admin Asociacion Jalisco',
        correo='asoc@jalisco.mx',
        contrasena_hash=hashear_contrasena('Clave123!'),
        rol='asociacion',
        asociacion_id=asoc_a.asociacion_id,
    )
    tecnico = Usuario(
        nombre='MVZ Tecnico Jalisco',
        correo='tecnico@jalisco.mx',
        contrasena_hash=hashear_contrasena('Clave123!'),
        rol='tecnico',
        asociacion_id=asoc_a.asociacion_id,
    )
    sesion.add_all([prod, trab, asoc_user, tecnico])
    sesion.commit()

    def override_get_db():
        try:
            yield sesion
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield {
            'cliente': cliente,
            'sesion': sesion,
            'rancho_1': rancho_1,
            'rancho_2': rancho_2,
            'rancho_otra': rancho_otra,
        }
    app.dependency_overrides.clear()
    sesion.close()


def test_productor_y_trabajador_nunca_ven_selector_de_rancho(entorno_multirancho):
    cliente = entorno_multirancho['cliente']

    for correo in ('prod@alfa.mx', 'trab@alfa.mx'):
        login = cliente.post(
            '/auth/login',
            data={'correo': correo, 'contrasena': 'Clave123!'},
            follow_redirects=False,
        )
        assert login.status_code == 303

        inicio = cliente.get('/')
        assert inicio.status_code == 200
        assert 'select-rancho-activo' not in inicio.text
        assert '/ranchos/seleccionar' not in inicio.text

        mi_rancho = cliente.get('/ranchos/mi-rancho')
        assert mi_rancho.status_code == 200
        assert 'select-rancho-activo' not in mi_rancho.text


def test_productor_no_puede_cambiar_rancho_en_el_servidor(entorno_multirancho):
    cliente = entorno_multirancho['cliente']
    rancho_2 = entorno_multirancho['rancho_2']

    cliente.post('/api/auth/login', json={'correo': 'prod@alfa.mx', 'contrasena': 'Clave123!'})

    # Intento via endpoint HTML
    resp_web = cliente.post(
        '/ranchos/seleccionar',
        data={'rancho_id': str(rancho_2.rancho_id), 'siguiente': '/'},
        follow_redirects=False,
    )
    assert resp_web.status_code == 403

    # Intento via API JSON
    resp_api = cliente.post(
        '/api/ranchos/activo',
        json={'rancho_id': str(rancho_2.rancho_id)},
    )
    assert resp_api.status_code == 403


def test_tecnico_cambia_de_rancho_y_ve_sus_animales_partos_y_pesajes(entorno_multirancho):
    cliente = entorno_multirancho['cliente']
    rancho_1 = entorno_multirancho['rancho_1']
    rancho_2 = entorno_multirancho['rancho_2']
    rancho_otra = entorno_multirancho['rancho_otra']

    login = cliente.post(
        '/auth/login',
        data={'correo': 'tecnico@jalisco.mx', 'contrasena': 'Clave123!'},
        follow_redirects=False,
    )
    assert login.status_code == 303

    # 1. El tecnico ve el selector con los 2 ranchos de su asociacion y nunca el de otra asociacion
    inicio_1 = cliente.get('/')
    assert inicio_1.status_code == 200
    assert 'select-rancho-activo' in inicio_1.text
    assert 'Rancho Alfa' in inicio_1.text
    assert 'Rancho Beta' in inicio_1.text
    assert 'Rancho Externo' not in inicio_1.text

    # Por defecto entra al primer rancho afiliado (Rancho Alfa) y ve sus animales, partos y pesajes
    assert 'ALFA-01' in inicio_1.text
    assert '54.5' in inicio_1.text
    assert 'BETA-01' not in inicio_1.text

    # 2. Cambia a Rancho Beta desde el selector sin volver a iniciar sesion
    cambiar = cliente.post(
        '/ranchos/seleccionar',
        data={'rancho_id': str(rancho_2.rancho_id), 'siguiente': '/ranchos/mi-rancho'},
        follow_redirects=False,
    )
    assert cambiar.status_code == 303
    assert cambiar.headers['location'] == '/ranchos/mi-rancho'
    assert NOMBRE_COOKIE_RANCHO_ACTIVO in cambiar.cookies

    # 3. Al abrir las pantallas, ahora muestra los animales, partos y pesajes de Rancho Beta
    detalle_beta = cliente.get('/ranchos/mi-rancho')
    assert detalle_beta.status_code == 200
    assert 'Rancho Beta' in detalle_beta.text
    assert 'BETA-01' in detalle_beta.text
    assert '62.0' in detalle_beta.text
    assert 'ALFA-01' not in detalle_beta.text

    inicio_2 = cliente.get('/')
    assert inicio_2.status_code == 200
    assert 'BETA-01' in inicio_2.text
    assert 'ALFA-01' not in inicio_2.text

    # 4. Tambien via API JSON el resumen refleja Rancho Beta
    resumen_api = cliente.get('/api/ranchos/activo/resumen')
    assert resumen_api.status_code == 200
    data = resumen_api.json()
    assert data['rancho']['rancho_id'] == str(rancho_2.rancho_id)
    assert data['animales'][0]['folio'] == 'BETA-01'
    assert data['partos'][0]['madre_folio'] == 'BETA-01'
    assert float(data['pesajes'][0]['peso_kg']) == 62.0

    # 5. Si intenta seleccionar un rancho de otra asociacion -> 403 Forbidden en servidor
    intruso = cliente.post(
        '/ranchos/seleccionar',
        data={'rancho_id': str(rancho_otra.rancho_id), 'siguiente': '/'},
        follow_redirects=False,
    )
    assert intruso.status_code == 403

    intruso_api = cliente.post(
        '/api/ranchos/activo',
        json={'rancho_id': str(rancho_otra.rancho_id)},
    )
    assert intruso_api.status_code == 403


def test_rol_asociacion_cambia_rancho_via_api_y_cookie_alterada_se_ignora(entorno_multirancho):
    cliente = entorno_multirancho['cliente']
    rancho_2 = entorno_multirancho['rancho_2']

    cliente.post('/api/auth/login', json={'correo': 'asoc@jalisco.mx', 'contrasena': 'Clave123!'})

    # Seleccionar Rancho Beta via API
    sel = cliente.post('/api/ranchos/activo', json={'rancho_id': str(rancho_2.rancho_id)})
    assert sel.status_code == 200
    assert sel.json()['nombre'] == 'Rancho Beta'

    activo = cliente.get('/api/ranchos/activo')
    assert activo.status_code == 200
    assert activo.json()['rancho_id'] == str(rancho_2.rancho_id)

    # Si se altera la firma de la cookie de rancho activo, vuelve al rancho por defecto sin error
    token = cliente.cookies.get(NOMBRE_COOKIE_RANCHO_ACTIVO)
    assert token is not None
    cliente.cookies.set(NOMBRE_COOKIE_RANCHO_ACTIVO, token[:-1] + ('0' if token[-1] != '0' else '1'))

    fallback = cliente.get('/api/ranchos/activo')
    assert fallback.status_code == 200
    assert fallback.json()['nombre'] == 'Rancho Alfa'
