from fastapi import APIRouter

router = APIRouter()


@router.get("/api/nacimientos")
def listar_nacimientos():
    return []