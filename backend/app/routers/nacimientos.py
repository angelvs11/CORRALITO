from fastapi import APIRouter

router = APIRouter()


@router.get("/api/nacimientos")
def api_nacimientos():
    return []

