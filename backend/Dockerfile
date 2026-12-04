# syntax=docker/dockerfile:1.14
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NAVIBOAT_ENVIRONMENT=production
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 naviboat
COPY --chmod=644 backend/alembic.ini ./
COPY --chmod=u=rwX,go=rX backend/alembic/ ./alembic/
COPY --chmod=u=rwX,go=rX backend/app/ ./app/
COPY --chmod=755 backend/start-production.sh ./
COPY --chmod=u=rwX,go=rX frontend/public/ /app/frontend/public/
USER naviboat

EXPOSE 8000
CMD ["./start-production.sh"]
