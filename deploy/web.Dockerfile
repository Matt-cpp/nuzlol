# Image web : front SvelteKit compilé (fichiers statiques) servi par Caddy, qui relaie /api.
FROM node:22-alpine AS build
RUN npm install -g pnpm@12.29.0
WORKDIR /src
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
RUN pnpm build

FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/build /srv
EXPOSE 80
