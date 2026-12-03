"""Pruebas de autenticacion, cookie firmada y rutas protegidas (CORE-02)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.core.security import NOMBRE_COOKIE_SESION
from app.main import app
from app.models.usuario import Usuario
from app.services.auth_service import USUARIOS_SEMILLA, sembrar_usuarios_prueba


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


def test_ruta_protegida_sin_sesion_redirige_a_login(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = cliente.get('/', follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == '/auth/login'


def test_api_protegida_sin_sesion_devuelve_401(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = cliente.get('/api/auth/yo')
    assert resp.status_code == 401


def test_registro_guarda_hash_bcrypt_y_no_texto_plano(cliente_y_db):
    cliente, sesion = cliente_y_db
    resp = cliente.post(
        '/auth/registro',
        data={
            'nombre': 'Samuel Prueba',
            'correo': 'samuel@rancho.mx',
            'contrasena': 'MiPasswordSegura123',
            'rol': 'productor',
            'nombre_rancho': 'Rancho El Roble',
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers['location'] == '/'
    assert NOMBRE_COOKIE_SESION in resp.cookies

    usuario_bd = sesion.query(Usuario).filter(Usuario.correo == 'samuel@rancho.mx').first()
    assert usuario_bd is not None
    assert usuario_bd.contrasena_hash != 'MiPasswordSegura123'
    assert usuario_bd.contrasena_hash.startswith('$2')
    assert usuario_bd.rancho_id is not None


def test_login_correcto_permite_acceder_a_rutas_protegidas(cliente_y_db):
    cliente, sesion = cliente_y_db
    sembrar_usuarios_prueba(sesion)

    resp = cliente.post(
        '/auth/login',
        data={'correo': 'productor@corralito.mx', 'contrasena': 'Productor123!'},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers['location'] == '/'
    assert NOMBRE_COOKIE_SESION in resp.cookies

    inicio = cliente.get('/')
    assert inicio.status_code == 200
    assert 'Samuel Gonzalez' in inicio.text

    yo = cliente.get('/api/auth/yo')
    assert yo.status_code == 200
    assert yo.json()['rol'] == 'productor'


def test_login_contrasena_incorrecta_rechaza_y_no_crea_cookie(cliente_y_db):
    cliente, sesion = cliente_y_db
    sembrar_usuarios_prueba(sesion)

    resp = cliente.post(
        '/auth/login',
        data={'correo': 'productor@corralito.mx', 'contrasena': 'ClaveEquivocada999'},
        follow_redirects=False,
    )
    assert resp.status_code == 401
    assert 'incorrectos' in resp.text.lower()
    assert NOMBRE_COOKIE_SESION not in resp.cookies


def test_cookie_alterada_es_rechazada(cliente_y_db):
    cliente, sesion = cliente_y_db
    sembrar_usuarios_prueba(sesion)

    cliente.post(
        '/auth/login',
        data={'correo': 'productor@corralito.mx', 'contrasena': 'Productor123!'},
    )
    token_original = cliente.cookies.get(NOMBRE_COOKIE_SESION)
    assert token_original is not None

    # Alterar un caracter de la cookie firmada
    cliente.cookies.set(NOMBRE_COOKIE_SESION, token_original[:-1] + ('a' if token_original[-1] != 'a' else 'b'))
    resp = cliente.get('/', follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == '/auth/login'


def test_logout_cierra_sesion(cliente_y_db):
    cliente, sesion = cliente_y_db
    sembrar_usuarios_prueba(sesion)

    cliente.post(
        '/auth/login',
        data={'correo': 'tecnico@corralito.mx', 'contrasena': 'Tecnico123!'},
    )
    assert cliente.get('/').status_code == 200

    salir = cliente.post('/auth/logout', follow_redirects=False)
    assert salir.status_code == 303
    assert salir.headers['location'] == '/auth/login'

    despues = cliente.get('/', follow_redirects=False)
    assert despues.status_code == 303
    assert despues.headers['location'] == '/auth/login'


def test_usuarios_semilla_cuatro_roles(cliente_y_db):
    cliente, sesion = cliente_y_db
    usuarios = sembrar_usuarios_prueba(sesion)
    roles_creados = {u.rol for u in usuarios}
    assert roles_creados == {'productor', 'trabajador', 'asociacion', 'tecnico'}

    for datos in USUARIOS_SEMILLA:
        resp = cliente.post(
            '/api/auth/login',
            json={'correo': datos['correo'], 'contrasena': datos['contrasena']},
        )
        assert resp.status_code == 200
        assert resp.json()['rol'] == datos['rol']
