"""Fixtures compartidas: BD SQLite en memoria, usuarios semilla y login.

SQLite no tiene esquemas: schema_translate_map quita el esquema agrotech
(mismo truco que tests/test_modelos.py y tests/test_auth.py).
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registra los modelos en Base.metadata)
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models import Animal, Rancho
from app.services.alimentacion import sembrar_ingredientes
from app.services.auth_service import USUARIOS_SEMILLA, registrar_usuario, sembrar_usuarios_prueba
from app.services.sanidad import sembrar_tipos_evento

CONTRASENAS = {u['rol']: (u['correo'], u['contrasena']) for u in USUARIOS_SEMILLA}


@pytest.fixture()
def entorno():
    """TestClient + sesion de BD con los 4 usuarios semilla (Rancho La Esperanza)."""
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
    # En produccion los catalogos los siembra Alembic; aqui se replica
    sembrar_ingredientes(sesion)
    sembrar_tipos_evento(sesion)
    usuarios = {u.rol: u for u in sembrar_usuarios_prueba(sesion)}
    with TestClient(app) as cliente:
        yield cliente, sesion, usuarios
    app.dependency_overrides.clear()
    sesion.close()


def entrar(cliente, rol):
    """Inicia sesion con el usuario semilla del rol indicado."""
    cliente.cookies.clear()
    correo, contrasena = CONTRASENAS[rol]
    resp = cliente.post('/api/auth/login', json={'correo': correo, 'contrasena': contrasena})
    assert resp.status_code == 200, resp.text


def otro_productor(cliente, sesion):
    """Crea un productor con rancho propio (otro rancho) e inicia su sesion."""
    usuario = registrar_usuario(sesion, nombre='Otro Productor', correo='otro@rancho.mx',
                                contrasena='OtroPass123', rol='productor', nombre_rancho='Rancho B')
    cliente.cookies.clear()
    resp = cliente.post('/api/auth/login', json={'correo': 'otro@rancho.mx', 'contrasena': 'OtroPass123'})
    assert resp.status_code == 200
    return usuario


def crear_animal(sesion, rancho_id, folio, sexo='hembra', **campos):
    """Agrega un animal al rancho y lo devuelve."""
    animal = Animal(rancho_id=rancho_id, folio=folio, sexo=sexo, **campos)
    sesion.add(animal)
    sesion.commit()
    return animal


def rancho_de(sesion, usuario) -> Rancho:
    """Rancho del usuario."""
    return sesion.get(Rancho, usuario.rancho_id)

