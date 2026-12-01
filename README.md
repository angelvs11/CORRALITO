# CORRALITO - OviApp

Aplicacion movil + panel web para la gestion de ranchos ovinos (AgroTech / UAG).

Tablero de tareas: https://trello.com/b/Txx6Jo8T/agrotech-oviapp

## Equipo

| Integrante | Area |
|---|---|
| Samuel Gonzalez | Nucleo: BD, login, roles, ficha, inventario, genealogia, offline |
| Fredy Serrano | Nacimientos, pesajes, Sabana Excel |
| Javier Arce | Alimentacion, destete, sanidad |
| Monica Rodriguez | Indicadores, mortalidad, reportes |
| Angel Valencia | AWS: cuenta, RDS, S3, seguridad |
| Ioannis Kafkarisios | AWS: backend, CI/CD, sincronizacion |

## Estructura

| Carpeta | Contenido |
|---|---|
| `backend/` | API en Python (FastAPI + Jinja2 + SQLAlchemy) |
| `bd/` | Modelo relacional (`modelo.dbml` y `modelo.png`) |
| `mobile/` | App movil |
| `infra/` | Infraestructura AWS |
| `docs/` | Diagramas y documentacion |

## Flujo de trabajo

1. `git checkout develop` y `git pull`
2. `git checkout -b feature/ID-descripcion` (ID = el de la tarjeta de Trello, ej. `feature/NAC-01-registro-partos`)
3. Commits con el formato `tipo(ID): mensaje` (tipos: feat, fix, docs, refactor, test, chore)
4. `git push -u origin feature/ID-descripcion` y abrir Pull Request hacia `develop`
5. Otro integrante revisa y aprueba; se hace merge y la tarjeta pasa a "Hecho"
6. Al cierre de cada entrega: Pull Request de `develop` a `main`

**Reglas:** nunca hacer push directo a `main` ni a `develop`, y nunca subir el archivo `.env`.

## Correr el backend localmente

```bash
cd backend
python -m venv venv
source venv/bin/activate   # en Windows: venv\Scripts\activate
pip install -r requirements.txt
pytest
uvicorn app.main:app --reload
```

## Usuarios semilla de prueba (CORE-02)

Para poblar la base de datos con un usuario de prueba por cada rol (asociados a `Rancho La Esperanza` y `Asociacion Ovinocultores de Jalisco`), ejecuta desde `backend/` con el entorno virtual activo y la base de datos migrada (`alembic upgrade head`):

```bash
python -m scripts.crear_usuarios_semilla
```

| Rol | Correo | Contrasena | Alcance |
|---|---|---|---|
| `productor` | `productor@corralito.mx` | `Productor123!` | Gestion completa de su rancho (`Rancho La Esperanza`) |
| `trabajador` | `trabajador@corralito.mx` | `Trabajador123!` | Cuenta rama de captura en corral dentro del mismo rancho |
| `asociacion` | `asociacion@corralito.mx` | `Asociacion123!` | Consulta y correcciones a nivel asociacion (multi-rancho) |
| `tecnico` | `tecnico@corralito.mx` | `Tecnico123!` | Consulta tecnica y validacion sanitaria (multi-rancho) |

### Uso de la dependencia `usuario_actual` en otros routers

Cualquier modulo puede proteger sus rutas importando `usuario_actual` desde `app.core.security`:

```python
from fastapi import APIRouter, Depends
from app.core.security import usuario_actual
from app.models.usuario import Usuario

router = APIRouter()

@router.get('/mi-ruta')
def vista_protegida(usuario: Usuario = Depends(usuario_actual)):
    # usuario.rancho_id sirve para filtrar los datos del rancho
    ...
```

### Uso de `rancho_activo_actual` en modulos multi-rancho (CORE-04)

Para que las pantallas y endpoints funcionen automaticamente tanto para un `productor`/`trabajador` como para un usuario `asociacion`/`tecnico` que cambio de rancho en el selector del menu, usa `requiere_rancho_activo` (o `rancho_activo_actual`):

```python
from fastapi import APIRouter, Depends
from app.core.security import requiere_rancho_activo, usuario_actual
from app.models.rancho import Rancho
from app.models.usuario import Usuario

router = APIRouter()

@router.get('/api/animales')
def listar_animales(
    usuario: Usuario = Depends(usuario_actual),
    rancho: Rancho = Depends(requiere_rancho_activo),
):
    # Filtra siempre por rancho.rancho_id (respeta el selector activo)
    ...
```

### Uso de permisos de cuentas rama (`requiere_permiso`) (CORE-05)

Para validar en el servidor que una cuenta rama (`trabajador`) tenga permiso de `ver`, `capturar`, `editar` o `exportar` (devolviendo `403 Forbidden` si no lo tiene), usa `requiere_permiso`:

```python
from fastapi import APIRouter, Depends
from app.core.security import requiere_permiso, requiere_rancho_activo
from app.models.rancho import Rancho
from app.models.usuario import Usuario

router = APIRouter()

@router.put('/api/animales/{animal_id}')
def editar_animal(
    animal_id: str,
    usuario: Usuario = Depends(requiere_permiso('editar')),
    rancho: Rancho = Depends(requiere_rancho_activo),
):
    # Si un trabajador no tiene permiso de editar, FastAPI devuelve 403 automaticamente
    ...
```
