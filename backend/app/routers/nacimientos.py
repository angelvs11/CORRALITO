from fastapi import APIRouter

router = APIRouter()

_nacimientos = []

@router.get("/api/nacimientos")
def listar_nacimientos():
    return _nacimientos

@router.post("/api/nacimientos")
def crear_nacimiento(datos: dict):
    _nacimientos.append(datos)
    return datos

from fastapi import HTTPException
@router.put("/api/nacimientos/{nacimiento_id}")
def editar_nacimiento(nacimiento_id: str):
    raise HTTPException(
        status_code=403,
        detail="Los productores no pueden editar partos registrados."
    )


@router.delete("/api/nacimientos/{nacimiento_id}")
def borrar_nacimiento(nacimiento_id: str):
    raise HTTPException(
        status_code=403,
        detail="Los productores no pueden eliminar partos registrados."
    )