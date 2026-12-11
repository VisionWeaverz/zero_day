#!/bin/sh
# Runs when the container starts (the nginx image runs /docker-entrypoint.d/*.sh).
# Writes /config.js so the same built image can point at any API without a rebuild.
set -eu

# Drop characters that could break out of the JS string.
API_URL_SAFE=$(printf '%s' "${API_URL:-/api}" | tr -d '"\\\n\r')

printf 'window.__APP_CONFIG__ = { API_URL: "%s" };\n' "$API_URL_SAFE" \
  > /usr/share/nginx/html/config.js

echo "runtime-config: API_URL=${API_URL_SAFE}"
