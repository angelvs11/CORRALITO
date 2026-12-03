#!/usr/bin/env bash
# Redespliega el backend en la EC2. Se corre DENTRO del servidor:
#   bash /home/ubuntu/CORRALITO/infra/redeploy.sh
# Tambien lo ejecuta el workflow de GitHub Actions (deploy.yml) via SSM.
set -euo pipefail

cd /home/ubuntu/CORRALITO
git fetch origin
git checkout develop
git pull --ff-only origin develop

cd backend
docker build -t oviapp-backend .

# Migraciones de la base de datos con la imagen nueva. Si fallan, el script se
# detiene aqui y el contenedor que esta corriendo no se toca.
docker run --rm --env-file /etc/oviapp.env oviapp-backend alembic upgrade head

docker rm -f oviapp-backend 2>/dev/null || true
docker run -d --name oviapp-backend --restart unless-stopped \
  --env-file /etc/oviapp.env -p 127.0.0.1:8000:8000 oviapp-backend

# Comprobacion: debe responder {"estado":"ok","base_de_datos":"ok"}
sleep 5
curl -fsS -m 15 http://127.0.0.1:8000/api/salud
echo
