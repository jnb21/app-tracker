# The frontend image: build the app with Node, then serve the files with Caddy, which also sends
# /api to the API. The browser sees one address, so the session cookie is first-party.
FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 80
