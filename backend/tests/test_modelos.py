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


def test_animal_tiene_columnas_separadas_y_nacimiento_id():
    columnas = Animal.__table__.columns.keys()
    for col in (
        'sexo', 'etapa', 'estado_reproductivo', 'estado',
        'fecha_baja', 'motivo_baja_id', 'rancho_id', 'nacimiento_id',
    ):
        assert col in columnas


def test_valores_por_defecto_tienen_server_default():
    columnas_con_default = [
        Animal.__table__.c.estado,
        Nacimiento.__table__.c.crias_nacidas,
        Rancho.__table__.c.dias_destete,
        Rancho.__table__.c.activo,
        Usuario.__table__.c.activo,
    ]
    for col in columnas_con_default:
        assert col.server_default is not None, f'Falta server_default en {col.table.name}.{col.name}'


def test_animal_puede_vincularse_a_nacimiento(db):
    rancho, madre = _rancho_y_madre(db)
    parto = Nacimiento(
        rancho_id=rancho.rancho_id,
        madre_id=madre.animal_id,
        fecha_parto=date(2026, 11, 15),
        crias_nacidas=1,
        crias_vivas=1,
    )
    db.add(parto)
    db.flush()

    cria = Animal(
        rancho_id=rancho.rancho_id,
        nacimiento_id=parto.nacimiento_id,
        madre_id=madre.animal_id,
        folio='C1',
        sexo='hembra',
        fecha_nacimiento=date(2026, 11, 15),
    )
    db.add(cria)
    db.flush()

    assert cria.nacimiento_id == parto.nacimiento_id
    assert cria.estado == 'activo'
    assert rancho.dias_destete == 75
    assert rancho.activo is True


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
