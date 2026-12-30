# The web pages and the https front door. Built from the repository root by deploy/compose.yml.
FROM node:24-alpine AS pages
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM caddy:2.11-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=pages /web/dist /srv/web
