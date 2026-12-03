"""Pruebas de seguridad (AWS-07): aislamiento por rancho, encabezados y SECRET_KEY.

Usan SQLite en memoria con un modelo de prueba, asi no dependen de la BD real
ni de que ya exista el login (CORE-02).
"""
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

from app.core import seguridad
from app.core.config import Configuracion
from app.core.db import Base
from app.main import app


class _BasePrueba(DeclarativeBase):
    pass


class AnimalPrueba(_BasePrueba):
    __tablename__ = 'animales_prueba'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rancho_id: Mapped[str] = mapped_column(String(36))
    arete: Mapped[str] = mapped_column(String(20))


RANCHO_A, RANCHO_B, RANCHO_C = 'rancho-a', 'rancho-b', 'rancho-c'

PRODUCTOR_A = SimpleNamespace(rol='productor', rancho_id=RANCHO_A)
TRABAJADOR_B = SimpleNamespace(rol='trabajador', rancho_id=RANCHO_B)
ASOCIACION_AB = SimpleNamespace(rol='asociacion', rancho_id=None, ranchos_ids=[RANCHO_A, RANCHO_B])


@pytest.fixture
def db():
    # StaticPool: una sola conexion que comparten la prueba y el TestClient (otro hilo)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    _BasePrueba.metadata.create_all(engine)
    with Session(engine) as sesion:
        sesion.add_all([
            AnimalPrueba(id=1, rancho_id=RANCHO_A, arete='A-80'),
            AnimalPrueba(id=2, rancho_id=RANCHO_A, arete='A-24'),
            AnimalPrueba(id=3, rancho_id=RANCHO_B, arete='B-30'),
            AnimalPrueba(id=4, rancho_id=RANCHO_C, arete='C-01'),
        ])
        sesion.commit()
        yield sesion


def _aretes(db, usuario):
    consulta = seguridad.filtrar_por_rancho(select(AnimalPrueba), AnimalPrueba, usuario)
    return sorted(a.arete for a in db.scalars(consulta))


def test_cada_rancho_solo_ve_lo_suyo(db):
    assert _aretes(db, PRODUCTOR_A) == ['A-24', 'A-80']
    assert _aretes(db, TRABAJADOR_B) == ['B-30']


def test_asociacion_ve_solo_sus_ranchos(db):
    assert _aretes(db, ASOCIACION_AB) == ['A-24', 'A-80', 'B-30']


def test_sin_usuario_o_sin_rancho_no_ve_nada(db):
    assert _aretes(db, None) == []
    assert _aretes(db, SimpleNamespace(rol='productor', rancho_id=None)) == []
    assert _aretes(db, SimpleNamespace(rol='tecnico', rancho_id=None, ranchos_ids=[])) == []


def test_obtener_de_otro_rancho_da_404(db):
    assert seguridad.obtener_del_rancho(db, AnimalPrueba, 1, PRODUCTOR_A).arete == 'A-80'
    with pytest.raises(Exception) as error:
        seguridad.obtener_del_rancho(db, AnimalPrueba, 3, PRODUCTOR_A)
    assert error.value.status_code == 404
    with pytest.raises(Exception) as error:
        seguridad.obtener_del_rancho(db, AnimalPrueba, 999, PRODUCTOR_A)
    assert error.value.status_code == 404


def test_no_puede_crear_en_otro_rancho():
    seguridad.exigir_rancho(PRODUCTOR_A, RANCHO_A)
    with pytest.raises(Exception) as error:
        seguridad.exigir_rancho(PRODUCTOR_A, RANCHO_B)
    assert error.value.status_code == 404


def test_endpoint_rancho_a_no_ve_ni_edita_animal_de_rancho_b(db):
    """El criterio de la tarjeta, de punta a punta con un endpoint de ejemplo."""
    api = FastAPI()
    usuario_actual = {'u': PRODUCTOR_A}

    def get_db():
        return db

    def get_usuario():
        return usuario_actual['u']

    @api.get('/animales/{animal_id}')
    def ver(animal_id: int, sesion=Depends(get_db), usuario=Depends(get_usuario)):
        return {'arete': seguridad.obtener_del_rancho(sesion, AnimalPrueba, animal_id, usuario).arete}

    @api.put('/animales/{animal_id}')
    def editar(animal_id: int, arete: str, sesion=Depends(get_db), usuario=Depends(get_usuario)):
        animal = seguridad.obtener_del_rancho(sesion, AnimalPrueba, animal_id, usuario)
        animal.arete = arete
        sesion.commit()
        return {'arete': animal.arete}

    cliente = TestClient(api)
    assert cliente.get('/animales/1').json() == {'arete': 'A-80'}
    assert cliente.get('/animales/3').status_code == 404
    assert cliente.put('/animales/3', params={'arete': 'HACK'}).status_code == 404
    assert db.get(AnimalPrueba, 3).arete == 'B-30'


def test_toda_tabla_de_datos_tiene_rancho_id():
    """Revision automatica: ninguna tabla nueva puede olvidar rancho_id."""
    import app.models  # noqa: F401  (registra los modelos en Base)

    sin_rancho = [
        tabla.name
        for tabla in Base.metadata.tables.values()
        if tabla.name not in seguridad.TABLAS_SIN_RANCHO and 'rancho_id' not in tabla.c
    ]
    assert sin_rancho == [], (
        f'Estas tablas no tienen rancho_id: {sin_rancho}. '
        'Agregalo, o si es un catalogo global agregala a TABLAS_SIN_RANCHO en app/core/seguridad.py'
    )


def test_encabezados_de_seguridad():
    cliente = TestClient(app)
    r = cliente.get('/')
    assert r.headers['x-content-type-options'] == 'nosniff'
    assert r.headers['x-frame-options'] == 'DENY'
    assert 'strict-transport-security' not in r.headers  # por HTTP no se manda HSTS
    r = cliente.get('/', headers={'CloudFront-Forwarded-Proto': 'https'})
    assert r.headers['strict-transport-security'].startswith('max-age=')


def test_produccion_exige_secret_key(monkeypatch):
    monkeypatch.setenv('ENTORNO', 'produccion')
    monkeypatch.setenv('SECRET_KEY', 'corta')
    with pytest.raises(RuntimeError, match='SECRET_KEY'):
        Configuracion().validar()
    monkeypatch.setenv('SECRET_KEY', 'x' * 48)
    Configuracion().validar()
    monkeypatch.setenv('ENTORNO', 'local')
    monkeypatch.setenv('SECRET_KEY', '')
    Configuracion().validar()  # en local no estorba
