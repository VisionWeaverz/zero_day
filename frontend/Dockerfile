# --- build stage: compile the React app to static files ---
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci || npm install
COPY . .
RUN npm run build

# --- runtime stage: nginx serves dist/ and proxies /api to the backend ---
FROM nginx:1.27-alpine

# Where nginx forwards /api/* (the API container inside the compose network).
ENV API_UPSTREAM=http://api:8000
# What the *browser* uses as the API base URL. "/api" = same origin via the proxy
# above, so it works from any machine. Set an absolute URL to bypass the proxy.
ENV API_URL=/api

COPY docker/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker/40-runtime-config.sh /docker-entrypoint.d/40-runtime-config.sh
RUN chmod +x /docker-entrypoint.d/40-runtime-config.sh
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
