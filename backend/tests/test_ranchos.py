"""Pruebas de alta, edicion y aislamiento de ranchos por productor (CORE-03)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.asociacion import Asociacion
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.services.auth_service import registrar_usuario


@pytest.fixture()
def cliente_y_db():
    """Crea un TestClient con BD SQLite en memoria aislada por prueba."""
    engine = create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    sesion = TestingSession()

    def override_get_db():
        try:
            yield sesion
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield cliente, sesion
    app.dependency_overrides.clear()
    sesion.close()


def test_pantalla_mi_rancho_sin_sesion_redirige_a_login(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = cliente.get('/ranchos/mi-rancho', follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == '/auth/login'


def test_registro_productor_crea_su_rancho_y_lo_edita_en_mi_rancho(cliente_y_db):
    cliente, sesion = cliente_y_db
    asoc = Asociacion(nombre='Asociacion Ovinocultores de Jalisco')
    sesion.add(asoc)
    sesion.commit()

    # 1. Al registrarse como productor, se crea automaticamente su rancho
    resp_reg = cliente.post(
        '/auth/registro',
        data={
            'nombre': 'Samuel Gonzalez',
            'correo': 'samuel@corralito.mx',
            'contrasena': 'Password123!',
            'rol': 'productor',
            'nombre_rancho': 'Rancho La Esperanza',
        },
        follow_redirects=False,
    )
    assert resp_reg.status_code == 303

    # 2. En el menu principal aparece el enlace a "Mi rancho"
    inicio = cliente.get('/')
    assert inicio.status_code == 200
    assert '/ranchos/mi-rancho' in inicio.text
    assert 'Mi rancho' in inicio.text

    # 3. Entra a "Mi rancho" y edita domicilio, propietario y asociacion
    pantalla = cliente.get('/ranchos/mi-rancho')
    assert pantalla.status_code == 200
    assert 'Rancho La Esperanza' in pantalla.text

    guardar = cliente.post(
        '/ranchos/mi-rancho',
        data={
            'nombre': 'Rancho La Esperanza Actualizado',
            'domicilio': 'Camino a Zapotlanejo km 5',
            'municipio': 'Zapotlanejo',
            'estado_geografico': 'Jalisco',
            'propietario': 'Samuel Gonzalez Lopez',
            'asociacion_id': str(asoc.asociacion_id),
            'dias_destete': '70',
        },
    )
    assert guardar.status_code == 200
    assert 'actualizaron correctamente' in guardar.text.lower()

    rancho_bd = sesion.query(Rancho).first()
    assert rancho_bd is not None
    assert rancho_bd.nombre == 'Rancho La Esperanza Actualizado'
    assert rancho_bd.domicilio == 'Camino a Zapotlanejo km 5'
    assert rancho_bd.propietario == 'Samuel Gonzalez Lopez'
    assert rancho_bd.asociacion_id == asoc.asociacion_id
    assert rancho_bd.dias_destete == 70


def test_un_rancho_por_productor_impide_crear_segundo_rancho(cliente_y_db):
    cliente, _ = cliente_y_db
    cliente.post(
        '/api/auth/registro',
        json={
            'nombre': 'Productor Uno',
            'correo': 'uno@rancho.mx',
            'contrasena': 'Password123!',
            'rol': 'productor',
            'nombre_rancho': 'Rancho Uno',
        },
    )

    resp_segundo = cliente.post(
        '/api/ranchos',
        json={
            'nombre': 'Rancho Extra',
            'domicilio': 'Calle Falsa 123',
            'propietario': 'Productor Uno',
        },
    )
    assert resp_segundo.status_code == 400
    assert 'un rancho por productor' in resp_segundo.json()['detail'].lower()


def test_alta_rancho_para_productor_sin_rancho_asignado(cliente_y_db):
    cliente, sesion = cliente_y_db
    # Usuario productor creado sin rancho_id previo
    from app.core.security import hashear_contrasena
    prod = Usuario(
        nombre='Productor Sin Rancho',
        correo='sinrancho@rancho.mx',
        contrasena_hash=hashear_contrasena('Clave123!'),
        rol='productor',
        rancho_id=None,
    )
    sesion.add(prod)
    sesion.commit()

    cliente.post('/api/auth/login', json={'correo': 'sinrancho@rancho.mx', 'contrasena': 'Clave123!'})
    alta = cliente.post(
        '/api/ranchos',
        json={
            'nombre': 'Rancho Nuevo',
            'domicilio': 'Km 12 Carretera Libre',
            'municipio': 'Zapopan',
            'estado_geografico': 'Jalisco',
            'propietario': 'Productor Sin Rancho',
            'dias_destete': 75,
        },
    )
    assert alta.status_code == 201
    cuerpo = alta.json()
    assert cuerpo['nombre'] == 'Rancho Nuevo'
    assert cuerpo['domicilio'] == 'Km 12 Carretera Libre'
    assert cuerpo['propietario'] == 'Productor Sin Rancho'


def test_productor_no_puede_ver_ni_editar_el_rancho_de_otro(cliente_y_db):
    cliente, sesion = cliente_y_db
    prod_a = registrar_usuario(
        sesion,
        nombre='Productor A',
        correo='proda@rancho.mx',
        contrasena='PasswordA123',
        rol='productor',
        nombre_rancho='Rancho Alfa',
    )
    prod_b = registrar_usuario(
        sesion,
        nombre='Productor B',
        correo='prodb@rancho.mx',
        contrasena='PasswordB123',
        rol='productor',
        nombre_rancho='Rancho Beta',
    )
    assert prod_a.rancho_id != prod_b.rancho_id

    # Iniciar sesion como Productor B
    login_b = cliente.post(
        '/api/auth/login',
        json={'correo': 'prodb@rancho.mx', 'contrasena': 'PasswordB123'},
    )
    assert login_b.status_code == 200

    # Al listar ranchos, Productor B solo ve Rancho Beta (nunca Rancho Alfa)
    lista = cliente.get('/api/ranchos')
    assert lista.status_code == 200
    ranchos_b = lista.json()
    assert len(ranchos_b) == 1
    assert ranchos_b[0]['rancho_id'] == str(prod_b.rancho_id)
    assert ranchos_b[0]['nombre'] == 'Rancho Beta'

    # Al intentar ver directamente el rancho de Productor A -> 403 Forbidden
    ver_a = cliente.get(f'/api/ranchos/{prod_a.rancho_id}')
    assert ver_a.status_code == 403

    # Al intentar editar el rancho de Productor A -> 403 Forbidden
    editar_a = cliente.put(
        f'/api/ranchos/{prod_a.rancho_id}',
        json={
            'nombre': 'Rancho Hackeado',
            'domicilio': 'Otro lado',
            'propietario': 'Productor B',
        },
    )
    assert editar_a.status_code == 403

    # La pantalla HTML 'Mi rancho' tampoco muestra nunca el rancho de Productor A
    html_b = cliente.get('/ranchos/mi-rancho')
    assert html_b.status_code == 200
    assert 'Rancho Beta' in html_b.text
    assert 'Rancho Alfa' not in html_b.text
