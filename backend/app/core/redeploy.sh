#!/usr/bin/env bash
# Redespliega el backend en la EC2. Correr DENTRO del servidor: bash ~/CORRALITO/infra/redeploy.sh
set -euo pipefail

cd ~/CORRALITO
git fetch origin
git checkout develop
git pull --ff-only origin develop

cd backend
docker build -t oviapp-backend .
docker rm -f oviapp-backend 2>/dev/null || true
docker run -d --name oviapp-backend --restart unless-stopped \
  --env-file /etc/oviapp.env -p 127.0.0.1:8000:8000 oviapp-backend

sleep 5
curl -fsS -m 15 http://127.0.0.1:8000/api/salud
echo