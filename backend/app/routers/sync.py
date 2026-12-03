"""POST /api/sync: recibe el lote de operaciones pendientes del celular (AWS-06)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import requiere_permiso, requiere_rancho_activo
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.schemas.sync import LoteEntrada, LoteSalida
from app.services.sync_service import aplicar_lote

router = APIRouter()


@router.post('/api/sync', response_model=LoteSalida)
def sincronizar(
    lote: LoteEntrada,
    usuario: Usuario = Depends(requiere_permiso('capturar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
    db: Session = Depends(get_db),
):
    """Aplica el lote sin duplicar. Responde 200 aunque algunas operaciones se rechacen:
    el detalle de cada una va en ``resultados``."""
    return aplicar_lote(db, usuario, rancho, lote.operaciones)
