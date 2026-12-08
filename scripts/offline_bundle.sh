#!/bin/sh
# Pack the offline demo for a laptop with no network: images + compose file in dist/ (see docker-compose.offline.yml).
set -eu
cd "$(dirname "$0")/.."
(cd web && npm ci --no-audit --no-fund && VITE_API_BASE=/api npx vite build --outDir dist-offline --emptyOutDir)
docker compose -f docker-compose.offline.yml build app
docker image inspect postgres:16 >/dev/null 2>&1 || docker pull postgres:16
mkdir -p dist
docker save bharatlca-auto:offline postgres:16 | gzip > dist/bharatlca-auto-offline.tar.gz
cp docker-compose.offline.yml dist/
ls -lh dist/
