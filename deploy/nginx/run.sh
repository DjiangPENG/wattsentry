#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CONTAINER=wattsentry-web

docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
docker run -d --name "$CONTAINER" --restart unless-stopped --network host \
  -v "$ROOT/frontend/dist:/usr/share/nginx/html:ro" \
  -v "$ROOT/deploy/tls:/etc/nginx/certs:ro" \
  -v "$ROOT/deploy/nginx/wattsentry-tls.conf:/etc/nginx/conf.d/default.conf:ro" \
  nginx:latest

sleep 1
docker ps --filter "name=$CONTAINER" --format '{{.Names}} {{.Status}}'
