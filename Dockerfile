# syntax=docker/dockerfile:1
# Zolvane app image — multi-stage build.
#
# Stage 1 builds the React frontend with Node. Stage 2 installs the
# Python package; the built frontend is staged at src/zolvane/static/,
# which the hatch build hook (hatch_build.py) reuses, so the Python
# stage needs no Node at all. The image runs `zolvane run` as a single
# worker (sessions live in process memory — see docs/DEPLOYMENT.md).
#
# Build:  docker build -t zolvane-app .
# Run:    docker run --rm -p 8000:8000 zolvane-app
#         (serves examples/counter.py; override CMD to run your own app,
#         e.g. mount it and run `zolvane run myapp.py --host 0.0.0.0`)
#
# Verified by the CI `docker` job (GitHub Actions): the image builds
# and the container answers /health (first green run 2026-12-09).
# No Docker is available in the development environment itself, so
# changes to this file are proven by CI, not locally.

FROM node:22-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml hatch_build.py README.md LICENSE ./
COPY src/ ./src/
COPY examples/ ./examples/
# Stage the built frontend where the wheel build hook expects it.
COPY --from=frontend /build/frontend/dist ./src/zolvane/static/
RUN pip install --no-cache-dir .
# Run as a non-root user: the app only needs to listen on port 8000
# (no privilege required) and read its own files.
RUN groupadd -r zolvane && useradd -r -g zolvane zolvane
USER zolvane
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["zolvane", "run", "examples/counter.py", "--host", "0.0.0.0", "--port", "8000"]
