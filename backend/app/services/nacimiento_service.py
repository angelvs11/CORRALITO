"""Logica de negocio para registro de partos (NAC-01)."""

from sqlalchemy.orm import Session
from datetime import date, timedelta
from app.models.animal import Animal
from app.models.nacimiento import Nacimiento


class ErrorNacimiento(ValueError):
    """Error de validacion durante el registro de un parto."""


def registrar_nacimiento(
    db: Session,
    rancho_id,
    madre_id,
    padre_id,
    fecha_parto,
    crias,
    foto_url=None,
    observaciones=None,
):
    madre = (
        db.query(Animal)
        .filter(
            Animal.animal_id == madre_id,
            Animal.rancho_id == rancho_id,
        )
        .first()
    )

    if madre is None:
        raise ErrorNacimiento(
            "La madre seleccionada no pertenece a este rancho."
        )

    if madre.sexo != "hembra":
        raise ErrorNacimiento(
            "La madre seleccionada debe ser hembra."
        )

    limite = date.today() - timedelta(days=30)

    if fecha_parto < limite:
        raise ErrorNacimiento(
            "Parto fuera de tiempo. Solicita el alta a la Asociacion con foto."
        )

    nacimiento = Nacimiento(
        rancho_id=rancho_id,
        madre_id=madre_id,
        padre_id=padre_id,
        fecha_parto=fecha_parto,
        crias_nacidas=1,
        crias_vivas=1,
        foto_url=foto_url,
        observaciones=observaciones,
    )

    madre.estado_reproductivo = "Lactancia"

    db.add(nacimiento)
    db.commit()
    db.refresh(nacimiento)

    from app.models.pesaje import Pesaje
    for cria in crias:
        if not cria["viva"]:
            continue

        animal = Animal(
            rancho_id=rancho_id,
            nacimiento_id=nacimiento.nacimiento_id,
            folio=cria["folio"],
            arete=cria["arete"],
            sexo=cria["sexo"],
            estado="activo",
            fecha_nacimiento=fecha_parto,
            motivo_ingreso="nacimiento",
            madre_id=madre_id,
            padre_id=padre_id,
        )

        db.add(animal)
        print("Creando cria:", cria)
        db.flush()

        pesaje = Pesaje(
            rancho_id=rancho_id,
            animal_id=animal.animal_id,
            fecha=fecha_parto,
            peso_kg=cria["peso_kg"],
            tipo="nacimiento",
        )

        db.add(pesaje)

    db.commit()

    return nacimiento
