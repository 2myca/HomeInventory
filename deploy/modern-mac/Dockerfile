FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY apps/web/package.json apps/web/package.json
WORKDIR /build/apps/web
RUN npm install --no-audit --no-fund
COPY apps/web/ ./
COPY spec/ /build/spec/
ARG BOXTRACK_BUILD_MODE=production
RUN case "$BOXTRACK_BUILD_MODE" in production|measured-preview) ;; *) exit 2;; esac && \
    npm run api:generate && npm run typecheck && npx vite build --config vite.local.config.ts --mode "$BOXTRACK_BUILD_MODE"

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/boxtrack_persistence/requirements.txt /tmp/persistence-requirements.txt
RUN pip install --no-cache-dir Flask==3.0.3 gunicorn==23.0.0 -r /tmp/persistence-requirements.txt
COPY services/boxtrack_application services/boxtrack_application
COPY services/boxtrack_persistence services/boxtrack_persistence
COPY services/boxtrack_http services/boxtrack_http
COPY services/boxtrack_local_auth services/boxtrack_local_auth
COPY services/boxtrack_local_api services/boxtrack_local_api
COPY tools/modern_mac tools/modern_mac
COPY deploy/modern-mac/gunicorn.conf.py /app/gunicorn.conf.py
COPY --from=frontend /build/apps/web/dist-local /opt/boxtrack/web
USER 10001:10001
CMD ["gunicorn", "-c", "/app/gunicorn.conf.py", "tools.modern_mac.runtime:create_app()"]
