FROM node:22-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ ./src/
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/workbench \
    IMPACT_MODE=server \
    IMPACT_PUBLIC_URL=http://localhost:8765 \
    IMPACT_DATABASE_URL=sqlite:////var/lib/impacttrace/impacttrace.db \
    IMPACT_REPOSITORY_ROOTS=/repositories

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git libstdc++6 openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 workbench \
    && useradd --uid 10001 --gid 10001 --create-home --home-dir /home/workbench workbench \
    && install -d -m 0750 -o workbench -g workbench /var/lib/impacttrace /repositories

WORKDIR /app/backend
COPY backend/requirements-runtime.txt backend/requirements-analysis.txt ./
RUN python -m pip install --no-cache-dir -r requirements-runtime.txt -r requirements-analysis.txt
COPY backend/app/ ./app/
COPY analysis/profiles/ /app/analysis/profiles/
COPY --from=frontend /build/frontend/dist/ /app/frontend/dist/

USER workbench
EXPOSE 8765
# HTTPX expects an unset proxy when Compose supplies an empty value.
ENTRYPOINT ["sh", "-c", "if [ -z \"$IMPACT_OPENAI_PROXY\" ]; then unset IMPACT_OPENAI_PROXY; fi; exec \"$@\"", "--"]
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8765"]
