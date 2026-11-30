"""Crea la app y registra los routers."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import inicio, salud
from app.services import fotos

app = FastAPI(title='OviApp')
app.mount('/static', StaticFiles(directory=str(Path(__file__).parent / 'static')), name='static')

# Fotos en local (sin S3_BUCKET_FOTOS): se sirven desde backend/media/.
# En AWS no se monta: las fotos solo se ven con URL firmada de S3.
if not fotos.usa_s3():
    fotos.CARPETA_LOCAL.mkdir(parents=True, exist_ok=True)
    app.mount(fotos.PREFIJO_URL_LOCAL, StaticFiles(directory=str(fotos.CARPETA_LOCAL)), name='media')

# Cada modulo agrega aqui su router: app.include_router(animales.router)
app.include_router(salud.router)
app.include_router(inicio.router)
