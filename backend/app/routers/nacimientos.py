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