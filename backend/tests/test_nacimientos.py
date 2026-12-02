from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from datetime import timedelta
from app.core.db import ESQUEMA, Base
from app.models.animal import Animal
from app.services.auth_service import registrar_usuario
from app.services.nacimiento_service import (
    ErrorNacimiento,
    registrar_nacimiento,
)
from fastapi.testclient import TestClient
from app.main import app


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


def test_no_permite_partos_de_mas_de_30_dias(sesion):
    productor = registrar_usuario(
        sesion,
        nombre="Samuel",
        correo="samuel4@test.com",
        contrasena="Password123!",
        rol="productor",
        nombre_rancho="Rancho Test",
    )

    madre = Animal(
        rancho_id=productor.rancho_id,
        folio="MADRE002",
        sexo="hembra",
        estado="activo",
    )

    sesion.add(madre)
    sesion.commit()

    with pytest.raises(ErrorNacimiento) as exc:
        registrar_nacimiento(
            db=sesion,
            rancho_id=productor.rancho_id,
            madre_id=madre.animal_id,
            padre_id=None,
            fecha_parto=date.today() - timedelta(days=31),
            crias=[],
        )

    assert "Asociacion" in str(exc.value)

def test_editar_parto_rechazado():
    cliente = TestClient(app)

    respuesta = cliente.put("/api/nacimientos/123")

    assert respuesta.status_code == 403


def test_borrar_parto_rechazado():
    cliente = TestClient(app)

    respuesta = cliente.delete("/api/nacimientos/123")

    assert respuesta.status_code == 403