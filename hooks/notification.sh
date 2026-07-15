#!/bin/bash
set -euo pipefail

PAYLOAD=$(cat)
HOST="${SUPERVISOR_HOST:-127.0.0.1}"
PORT="${SUPERVISOR_PORT:-8765}"

curl -sfX POST "http://${HOST}:${PORT}/hooks/notification" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD" > /dev/null 2>&1 || true

exit 0
