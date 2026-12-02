from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401

from app.core.db import ESQUEMA, Base
from app.models.animal import Animal
from app.services.auth_service import registrar_usuario
from app.services.nacimiento_service import (
    ErrorNacimiento,
    registrar_nacimiento,
)


@pytest.fixture()
def sesion():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {ESQUEMA: None}},
    )

    Base.metadata.create_all(engine)

    TestingSession = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    sesion = TestingSession()

    yield sesion

    sesion.close()


def test_madre_debe_ser_hembra(sesion):
    productor = registrar_usuario(
        sesion,
        nombre="Samuel",
        correo="samuel@test.com",
        contrasena="Password123!",
        rol="productor",
        nombre_rancho="Rancho Test",
    )

    macho = Animal(
        rancho_id=productor.rancho_id,
        folio="M001",
        sexo="macho",
        estado="activo",
    )

    sesion.add(macho)
    sesion.commit()

    with pytest.raises(ErrorNacimiento):
        registrar_nacimiento(
            db=sesion,
            rancho_id=productor.rancho_id,
            madre_id=macho.animal_id,
            padre_id=None,
            fecha_parto=date.today(),
            crias=[],
        )


def test_madre_pasa_a_lactancia(sesion):
    productor = registrar_usuario(
        sesion,
        nombre="Samuel",
        correo="samuel2@test.com",
        contrasena="Password123!",
        rol="productor",
        nombre_rancho="Rancho Test",
    )

    hembra = Animal(
        rancho_id=productor.rancho_id,
        folio="H001",
        sexo="hembra",
        estado="activo",
    )

    sesion.add(hembra)
    sesion.commit()

    registrar_nacimiento(
        db=sesion,
        rancho_id=productor.rancho_id,
        madre_id=hembra.animal_id,
        padre_id=None,
        fecha_parto=date.today(),
        crias=[]
    )

    sesion.refresh(hembra)

    assert hembra.estado_reproductivo == "Lactancia"


def test_crea_cria_viva(sesion):
    productor = registrar_usuario(
        sesion,
        nombre="Samuel",
        correo="samuel3@test.com",
        contrasena="Password123!",
        rol="productor",
        nombre_rancho="Rancho Test",
    )

    madre = Animal(
        rancho_id=productor.rancho_id,
        folio="MADRE001",
        sexo="hembra",
        estado="activo",
    )

    sesion.add(madre)
    sesion.commit()

    registrar_nacimiento(
        db=sesion,
        rancho_id=productor.rancho_id,
        madre_id=madre.animal_id,
        padre_id=None,
        fecha_parto=date.today(),
        crias=[
            {
                "folio": "CRIA001",
                "sexo": "hembra",
                "peso_kg": 3.5,
                "viva": True,
                "arete": "A001",
            }
        ],
    )

    animal = (
        sesion.query(Animal)
        .filter(Animal.folio == "CRIA001")
        .first()
    )

    assert animal is not None
    assert animal.madre_id == madre.animal_id