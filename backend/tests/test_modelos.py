"""Pruebas del modelo de datos (CORE-01).

Corren en SQLite en memoria: schema_translate_map quita el esquema agrotech porque
SQLite no tiene esquemas. Las pruebas contra PostgreSQL real se hacen con Alembic.
"""
import uuid
from datetime import date

import pytest
from sqlalchemy import Uuid, create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.db import ESQUEMA, Base
import app.models  # noqa: F401  (registra los modelos en Base.metadata)
from app.models import Animal, Nacimiento, Pesaje, Rancho, Usuario

TABLAS = {
    'asociaciones', 'ranchos', 'usuarios', 'corrales', 'razas', 'animales',
    'nacimientos', 'pesajes', 'tipos_evento_sanitario', 'eventos_sanitarios',
    'motivos_baja', 'bajas', 'ingredientes', 'precios_ingredientes',
    'formulas', 'formulas_ingredientes', 'bitacora_correcciones',
}


@pytest.fixture()
def db():
    """Sesion sobre SQLite en memoria con todas las tablas."""
    engine = create_engine('sqlite://', execution_options={'schema_translate_map': {ESQUEMA: None}})
    Base.metadata.create_all(engine)
    sesion = sessionmaker(bind=engine)()
    yield sesion
    sesion.close()


def _rancho_y_madre(db):
    rancho = Rancho(nombre='R1')
    db.add(rancho)
    db.flush()
    madre = Animal(rancho_id=rancho.rancho_id, folio='M1', sexo='hembra')
    db.add(madre)
    db.flush()
    return rancho, madre


def _debe_fallar(db):
    """Fuerza el flush y confirma que la BD rechaza el dato."""
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_todas_las_tablas_estan_en_el_esquema_agrotech():
    tablas = {t.name for t in Base.metadata.tables.values()}
    assert TABLAS <= tablas
    assert all(t.schema == ESQUEMA for t in Base.metadata.tables.values())


def test_llaves_primarias_uuid_llamadas_tabla_id():
    for tabla in Base.metadata.tables.values():
        pk = list(tabla.primary_key.columns)
        assert len(pk) == 1, tabla.name
        assert isinstance(pk[0].type, Uuid), tabla.name
        assert pk[0].name.endswith('_id'), tabla.name


def test_hay_al_menos_3_catalogos():
    assert {'razas', 'tipos_evento_sanitario', 'motivos_baja'} <= {t.name for t in Base.metadata.tables.values()}


def test_animal_tiene_columnas_separadas():
    columnas = Animal.__table__.columns.keys()
    for col in ('sexo', 'etapa', 'estado_reproductivo', 'estado', 'fecha_baja', 'motivo_baja_id', 'rancho_id'):
        assert col in columnas


def test_se_crean_las_tablas(db):
    assert TABLAS <= set(inspect(db.get_bind()).get_table_names())


def test_folio_unico_por_rancho(db):
    rancho, _ = _rancho_y_madre(db)
    db.add(Animal(rancho_id=rancho.rancho_id, folio='M1', sexo='macho'))
    _debe_fallar(db)


def test_rol_invalido_se_rechaza(db):
    db.add(Usuario(nombre='X', correo='x@x.com', contrasena_hash='h', rol='dios'))
    _debe_fallar(db)


def test_animal_no_es_su_propia_madre_ni_padre(db):
    rancho, _ = _rancho_y_madre(db)
    animal_id = uuid.uuid4()
    db.add(Animal(animal_id=animal_id, rancho_id=rancho.rancho_id, folio='X', sexo='hembra', madre_id=animal_id))
    _debe_fallar(db)
    db.add(Animal(animal_id=animal_id, rancho_id=rancho.rancho_id, folio='X', sexo='macho', padre_id=animal_id))
    _debe_fallar(db)


@pytest.mark.parametrize('peso', [0, -3])
def test_peso_debe_ser_positivo(db, peso):
    rancho, madre = _rancho_y_madre(db)
    db.add(Pesaje(rancho_id=rancho.rancho_id, animal_id=madre.animal_id, fecha=date(2026, 11, 30), peso_kg=peso))
    _debe_fallar(db)


@pytest.mark.parametrize('nacidas,vivas', [(0, None), (6, None), (2, 3)])
def test_crias_fuera_de_regla_se_rechazan(db, nacidas, vivas):
    rancho, madre = _rancho_y_madre(db)
    db.add(Nacimiento(rancho_id=rancho.rancho_id, madre_id=madre.animal_id, fecha_parto=date(2026, 11, 1),
                      crias_nacidas=nacidas, crias_vivas=vivas))
    _debe_fallar(db)


def test_destete_debe_ser_despues_del_parto(db):
    rancho, madre = _rancho_y_madre(db)
    db.add(Nacimiento(rancho_id=rancho.rancho_id, madre_id=madre.animal_id, fecha_parto=date(2026, 11, 1),
                      crias_nacidas=1, fecha_destete=date(2026, 10, 1)))
    _debe_fallar(db)


def test_nacimiento_valido_se_acepta(db):
    rancho, madre = _rancho_y_madre(db)
    db.add(Nacimiento(rancho_id=rancho.rancho_id, madre_id=madre.animal_id, fecha_parto=date(2026, 11, 1),
                      crias_nacidas=2, crias_vivas=2, fecha_destete=date(2027, 1, 15)))
    db.flush()


def test_animal_se_liga_a_su_nacimiento(db):
    rancho, madre = _rancho_y_madre(db)
    parto = Nacimiento(rancho_id=rancho.rancho_id, madre_id=madre.animal_id,
                       fecha_parto=date(2026, 11, 1), crias_nacidas=1)
    db.add(parto)
    db.flush()
    cria = Animal(rancho_id=rancho.rancho_id, folio='C1', sexo='macho',
                  madre_id=madre.animal_id, nacimiento_id=parto.nacimiento_id)
    db.add(cria)
    db.flush()
    assert cria.nacimiento.nacimiento_id == parto.nacimiento_id


def test_valores_por_defecto_existen_en_la_bd(db):
    """Un INSERT por SQL (semillas, importar la Sabana) no debe fallar por NOT NULL."""
    from sqlalchemy import text
    rancho_id, animal_id, parto_id = (uuid.uuid4().hex for _ in range(3))
    db.execute(text("INSERT INTO ranchos (rancho_id, nombre) VALUES (:r, 'R')"), {'r': rancho_id})
    db.execute(text("INSERT INTO animales (animal_id, rancho_id, folio, sexo) VALUES (:a, :r, 'A1', 'hembra')"),
               {'a': animal_id, 'r': rancho_id})
    db.execute(text("INSERT INTO nacimientos (nacimiento_id, rancho_id, madre_id, fecha_parto) "
                    "VALUES (:n, :r, :a, '2026-11-01')"), {'n': parto_id, 'r': rancho_id, 'a': animal_id})
    estado = db.execute(text("SELECT estado FROM animales")).scalar()
    dias, activo = db.execute(text("SELECT dias_destete, activo FROM ranchos")).one()
    crias = db.execute(text("SELECT crias_nacidas FROM nacimientos")).scalar()
    assert (estado, dias, bool(activo), crias) == ('activo', 75, True, 1)


def test_tipo_de_pesaje_invalido_se_rechaza(db):
    rancho, madre = _rancho_y_madre(db)
    db.add(Pesaje(rancho_id=rancho.rancho_id, animal_id=madre.animal_id, fecha=date(2026, 11, 30),
                  peso_kg=30, tipo='rutina'))
    _debe_fallar(db)


def test_tipos_de_pesaje_validos_se_aceptan(db):
    rancho, madre = _rancho_y_madre(db)
    for tipo in ('nacimiento', 'destete', '120d', '150d', 'evaluacion'):
        db.add(Pesaje(rancho_id=rancho.rancho_id, animal_id=madre.animal_id, fecha=date(2026, 11, 30),
                      peso_kg=30, tipo=tipo))
    db.flush()
