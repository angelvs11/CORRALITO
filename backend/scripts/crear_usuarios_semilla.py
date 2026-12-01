"""Script para poblar los 4 usuarios semilla de prueba (uno por rol).

Uso desde backend/:
    python -m scripts.crear_usuarios_semilla
"""
import sys
from pathlib import Path

# Permite ejecutar tanto con `python -m scripts.crear_usuarios_semilla` como directo
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
if str(RAIZ_BACKEND) not in sys.path:
    sys.path.insert(0, str(RAIZ_BACKEND))

from app.core.db import SessionLocal  # noqa: E402
from app.services.auth_service import USUARIOS_SEMILLA, sembrar_usuarios_prueba  # noqa: E402


def main() -> None:
    db = SessionLocal()
    try:
        usuarios = sembrar_usuarios_prueba(db)
        print(f'Usuarios semilla listos ({len(usuarios)}):')
        for u, datos in zip(usuarios, USUARIOS_SEMILLA):
            print(f"  - [{u.rol}] {u.correo} / {datos['contrasena']}")
    finally:
        db.close()


if __name__ == '__main__':
    main()
