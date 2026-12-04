# syntax=docker/dockerfile:1.14
FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build && mkdir /policy && node nginx/generate-policy.mjs /policy

FROM nginxinc/nginx-unprivileged:1.28-alpine
ENV PORT=8080 NAVIBOAT_API_UPSTREAM=backend:8000 NAVIBOAT_SITE_SCHEME=http \
    NGINX_ENVSUBST_FILTER="^(PORT|NAVIBOAT_API_UPSTREAM|NAVIBOAT_SITE_SCHEME)$"
COPY --from=build --chmod=u=rwX,go=rX /app/dist/ /usr/share/nginx/html/
COPY --from=build --chown=101:101 /policy/ /etc/nginx/conf.d/
COPY --chmod=644 frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
USER root
RUN chmod 755 /etc/nginx/templates
USER 101

EXPOSE 8080
