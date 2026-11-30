"""Crea la app y registra los routers."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import inicio, salud

app = FastAPI(title='OviApp')
app.mount('/static', StaticFiles(directory=str(Path(__file__).parent / 'static')), name='static')

# Cada modulo agrega aqui su router: app.include_router(animales.router)
app.include_router(salud.router)
app.include_router(inicio.router)

# Seguridad (AWS-07): encabezados en todas las respuestas y SECRET_KEY obligatoria en produccion
from app.core.config import config  # noqa: E402
from app.core.seguridad import agregar_encabezados_seguridad  # noqa: E402

config.validar()
agregar_encabezados_seguridad(app)
