"""Crea la app, registra los routers y maneja redirecciones de sesion."""
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.security import SesionRequerida
from app.routers import animales, auth, bajas, costos, desecho, equipo, indicadores, inicio, ranchos, salud, sync
from app.services import fotos

app = FastAPI(title='OviApp - Corralito')
app.mount('/static', StaticFiles(directory=str(Path(__file__).parent / 'static')), name='static')


@app.exception_handler(SesionRequerida)
def manejar_sesion_requerida(request: Request, exc: SesionRequerida):
    """Redirige a /auth/login cuando se intenta entrar a una ruta protegida sin sesion."""
    return RedirectResponse(url='/auth/login', status_code=status.HTTP_303_SEE_OTHER)


# Fotos en local (sin S3_BUCKET_FOTOS): se sirven desde backend/media/.
# En AWS no se monta: las fotos solo se ven con URL firmada de S3.
if not fotos.usa_s3():
    fotos.CARPETA_LOCAL.mkdir(parents=True, exist_ok=True)
    app.mount(fotos.PREFIJO_URL_LOCAL, StaticFiles(directory=str(fotos.CARPETA_LOCAL)), name='media')

# Cada modulo agrega aqui su router: app.include_router(animales.router)
app.include_router(salud.router)
app.include_router(auth.router)
app.include_router(ranchos.router)
app.include_router(equipo.router)
app.include_router(animales.router)
app.include_router(bajas.router)
app.include_router(desecho.router)
app.include_router(costos.router)
app.include_router(indicadores.router)
app.include_router(sync.router)
app.include_router(inicio.router)

# Seguridad (AWS-07): encabezados en todas las respuestas y SECRET_KEY obligatoria en produccion
from app.core.config import config  # noqa: E402
from app.core.seguridad import agregar_encabezados_seguridad  # noqa: E402

config.validar()
agregar_encabezados_seguridad(app)
