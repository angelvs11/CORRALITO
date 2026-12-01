"""Crea la app, registra los routers y maneja redirecciones de sesion."""
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.security import SesionRequerida
from app.routers import animales, auth, bajas, costos, desecho, equipo, inicio, ranchos, salud

app = FastAPI(title='OviApp - Corralito')
app.mount('/static', StaticFiles(directory=str(Path(__file__).parent / 'static')), name='static')


@app.exception_handler(SesionRequerida)
def manejar_sesion_requerida(request: Request, exc: SesionRequerida):
    """Redirige a /auth/login cuando se intenta entrar a una ruta protegida sin sesion."""
    return RedirectResponse(url='/auth/login', status_code=status.HTTP_303_SEE_OTHER)


# Cada modulo agrega aqui su router: app.include_router(animales.router)
app.include_router(bajas.router)
app.include_router(salud.router)
app.include_router(auth.router)
app.include_router(ranchos.router)
app.include_router(equipo.router)
app.include_router(animales.router)
app.include_router(bajas.router)
app.include_router(desecho.router)
app.include_router(costos.router)
app.include_router(inicio.router)
