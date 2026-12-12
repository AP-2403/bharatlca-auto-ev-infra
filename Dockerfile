# Stage "dev" (docker-compose.yml): API and tests; the repository is bind-mounted over /app.
FROM python:3.12-slim AS dev
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
# Install dependencies first (cached layer), then the code.
RUN pip install --upgrade pip && \
    python -c "import tomllib;d=tomllib.load(open('pyproject.toml','rb'))['project'];print('\n'.join(d['dependencies']+d['optional-dependencies']['dev']))" > /tmp/req.txt && \
    pip install -r /tmp/req.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Stage "offline" (docker-compose.offline.yml): dashboard + API on port 8080, no network needed (PDF §6.1, §6.3).
# The dashboard is built on the host first (scripts/offline_bundle.sh: VITE_API_BASE=/api -> web/dist-offline).
FROM dev AS offline
COPY web/dist-offline /app/web/dist
# Serve the committed snapshots (A-DEP-09 in ingestion/snapshot.py); fewer glibc memory arenas.
ENV PORT=8080 BHARATLCA_SNAPSHOT_MODE=serve MALLOC_ARENA_MAX=2
EXPOSE 8080
CMD ["python", "-m", "scripts.offline_start"]
