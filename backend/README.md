# backend

API en Python 3.12 con FastAPI + SQLAlchemy 2.x + Alembic y pantallas Jinja2 mobile-first (stack definido en SETUP-03; reglas en `AGENTS.md`).

Responsables: Samuel (nucleo), Fredy (nacimientos, pesajes, Excel), Javier (alimentacion, sanidad), Monica (indicadores, reportes), Ioannis (esqueleto e infraestructura).

## Estructura

| Ruta | Contenido |
|---|---|
| `app/main.py` | Crea la app y registra los routers |
| `app/core/` | `config.py` (lee .env), `db.py` (sesion, `get_db`, `Base`), `security.py` (bcrypt), `plantillas.py` (Jinja2) |
| `app/models/` | Un archivo por entidad |
| `app/schemas/` | Modelos Pydantic de entrada/salida |
| `app/routers/` | Un archivo por modulo (ya estan `salud` e `inicio`) |
| `app/services/` | Logica de negocio |
| `app/templates/` | `base.html` (menu mobile-first) y una carpeta por modulo |
| `app/static/` | css, js, imagenes |
| `alembic/` | Migraciones |
| `tests/` | `test_<modulo>.py` |

## Correrlo en local

1. En la raiz del repo, copia `.env.example` como `.env` (no se sube a GitHub).
2. Levanta PostgreSQL local (opcional, para probar la BD): `cd backend && docker compose up -d`.
3. Instala y corre:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abre `http://localhost:8000/` (inicio) y `http://localhost:8000/api/salud`. Con la BD arriba debe decir `base_de_datos: ok`.

## Pruebas

```bash
pytest
```

No necesitan base de datos.

## Fotos (partos, ejemplares, campeonatos)

Usa `app/services/fotos.py`; nunca guardes archivos a mano ni URLs en la BD.

```python
from fastapi import File, UploadFile
from app.services import fotos

@router.post('/nacimientos')
async def registrar(foto: UploadFile = File(...), ...):
    try:
        clave = await fotos.subir_upload(foto, rancho_id=rancho.id, categoria='nacimientos')
    except fotos.FotoInvalida as e:
        ...  # mostrar str(e) en el formulario
    nacimiento.foto_clave = clave        # en la BD va la CLAVE

# en la ficha:
url = fotos.url_foto(nacimiento.foto_clave)   # <img src="{{ url }}">
```

- Categorias: `nacimientos`, `ejemplares`, `campeonatos`, `correcciones`.
- Maximo 5 MB; solo JPG, PNG, WEBP o HEIC (se revisan los bytes, no el nombre).
- **Local** (sin `S3_BUCKET_FOTOS`): se guardan en `backend/media/` y se ven en `/media/...`.
- **AWS** (con `S3_BUCKET_FOTOS`): van al bucket privado y `url_foto` da una URL firmada que dura 1 hora. Los permisos vienen del rol de la EC2, sin llaves en el codigo.
- Los formularios con archivo necesitan `python-multipart` (PR #5 de Giannis) y `<form enctype="multipart/form-data">`.

## Como agregar tu parte

- **Un router:** crea `app/routers/<modulo>.py` con `router = APIRouter()` y registralo en `app/main.py` (`app.include_router(<modulo>.router)`). Usa `Depends(get_db)` para la sesion.
- **Un modelo:** crea `app/models/<entidad>.py` heredando de `Base` (`app.core.db`), importalo en `app/models/__init__.py` y genera la migracion:
  ```bash
  alembic revision --autogenerate -m "descripcion"
  alembic upgrade head
  ```
- **Una pantalla:** crea `app/templates/<modulo>/<pantalla>.html` con `{% extends 'base.html' %}` y respondela con `plantillas.TemplateResponse(request, '<modulo>/<pantalla>.html', {...})` (`from app.core.plantillas import plantillas`).
- **Una prueba:** `tests/test_<modulo>.py`.

Los cambios a `models/` y `core/` son compartidos: van en un PR propio y se avisan al equipo.

## Alimentacion, destetes y sanidad (Javier: ALI-01, ALI-02, ALI-03, DES-01, SAN-01)

| Tarjeta | Pantalla | API |
|---|---|---|
| ALI-01 Catalogo de granos y forrajes | `/alimentacion/ingredientes` | `GET /api/ingredientes`, `PUT /api/ingredientes/{id}/precio` |
| ALI-02 Formulas de las 5 etapas | `/alimentacion`, `/alimentacion/formulas/{id}` | `GET /api/formulas`, `GET /api/formulas/{id}`, `PUT /api/formulas/{id}/ingredientes` |
| ALI-03 Simulador de sustitucion | `/alimentacion/formulas/{id}` (abajo) | `POST /api/formulas/{id}/simular` (`guardar: true` aplica el cambio) |
| DES-01 Alerta de destete | `/destetes` | `GET /api/destetes/alertas`, `POST /api/destetes/{nacimiento_id}/confirmar` |
| SAN-01 Cartilla sanitaria | `/sanidad`, `/sanidad/registrar`, `/sanidad/animales/{id}` | `GET /api/sanidad/tipos`, `POST /api/sanidad/eventos`, `GET /api/sanidad/animales/{id}/cartilla`, `GET /api/sanidad/proximas`, `GET /api/sanidad/retiro` |

Reglas implementadas (logica en `app/services/alimentacion.py`, `destetes.py`, `sanidad.py`):

- El % de proteina de cada ingrediente es fijo (catalogo global, sembrado por la migracion `3a7c9d2e41b5`). El precio por kg lo captura solo el **productor** para su rancho.
- % proteina de una formula = suma(% inclusion x % proteina) / 100; costo por kg = suma(% inclusion x precio por kg) / 100. Los % deben sumar 100.
- Cada rancho recibe 5 formulas de referencia (lactancia 16 %, crecimiento 18 %, desarrollo 15 %, engorda 14 %, mantenimiento 10 % de proteina) la primera vez que abre Alimentacion. Son orientativas: productor o tecnico las ajustan.
- Destete programado = fecha de parto + `ranchos.dias_destete` (75 por defecto). La alerta muestra partos vencidos, de hoy y de los proximos 7 dias. Al confirmar, la madre pasa de `lactancia` a `mantenimiento` y su dieta cambia a la formula de mantenimiento (si ya esta `gestante` no se toca).
- Cartilla: una aplicacion se registra a uno o varios animales; `fecha_proxima` genera el aviso de refuerzo y `dias_retiro` marca al animal como "no vender a rastro" hasta fecha + dias.
- Permisos: asociacion solo consulta; trabajador confirma destetes, registra sanidad y simula (sin guardar).
- Asociacion/Tecnico eligen rancho con `?rancho_id=` (ranchos de su asociacion). Cuando se junte AWS-07, `services/rancho_actual.py` puede delegar en `core/seguridad.py`.
