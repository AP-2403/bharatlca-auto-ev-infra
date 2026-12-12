# The public API image (docs/deploy.md): vercel.json service "api" builds this file with the repository root as
# its build context. The API alone, mounted under /api (api/hosted.py); the web app is served by Vercel as static
# files. Runtime dependencies only (no test tools), a non-root user, and the port from $PORT (default 8080).
#
# Build and run it locally (from the repository root):
#   docker build -f deploy/api/Dockerfile -t bharatlca-auto:hosted .
#   docker run --rm -p 8080:8080 -e DATABASE_URL=... -e DATABASE_READER_URL=... bharatlca-auto:hosted
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8080
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --upgrade pip && \
    python -c "import tomllib;print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /tmp/req.txt && \
    pip install -r /tmp/req.txt && rm /tmp/req.txt
COPY . .
# The app runs as a user that cannot write to /app: a release's copy of the contributed data and the sign-off
# record go to /tmp, which belongs to one running copy only (A-DEP-07 in api/hosted.py).
# A rebuilt data-gap ranking (Maintenance, A-G-08) goes to /tmp too; the shipped one in data/processed is read until then.
# BHARATLCA_DEV_CORS stays unset (off): the web app and the API share one address on the hosted site.
ENV BHARATLCA_CONTRIB_DIR=/tmp/contrib BHARATLCA_SIGNOFFS_FILE=/tmp/signoffs.csv BHARATLCA_GAPS_DIR=/tmp/gaps
# The committed snapshots of the source documents are served as they are (A-DEP-09 in ingestion/snapshot.py), and
# fewer glibc memory arenas let the memory fall back after a busy spell.
ENV BHARATLCA_SNAPSHOT_MODE=serve MALLOC_ARENA_MAX=2
RUN useradd --system --uid 10001 --no-create-home bharatlca
USER bharatlca
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn api.hosted:app --host 0.0.0.0 --port \"${PORT:-8080}\" --no-server-header --no-access-log --timeout-graceful-shutdown 25"]
