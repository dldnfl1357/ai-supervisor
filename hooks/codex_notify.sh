#!/bin/bash
# Codex notify wrapper.
# Codex invokes this with argv + stdin JSON when the configured events fire.
# We: (1) log everything for empirical inspection, (2) POST to Supervisor,
# (3) optionally chain to whatever notify command was previously configured
# (set CODEX_NOTIFY_CHAIN to keep that other notifier working).

set -uo pipefail

SUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="$SUP_DIR/logs/codex_notify.log"
HOST="${SUPERVISOR_HOST:-127.0.0.1}"
PORT="${SUPERVISOR_PORT:-8765}"
CHAIN="${CODEX_NOTIFY_CHAIN:-}"

mkdir -p "$(dirname "$LOG")"

ARGV_JOINED="$*"
STDIN_DATA=""
if [ ! -t 0 ]; then
  STDIN_DATA=$(cat)
fi

{
  echo "=== $(date -Iseconds) ==="
  echo "argc: $#"
  for i in "$@"; do echo "  arg: $i"; done
  if [ -n "$STDIN_DATA" ]; then
    echo "stdin:"
    printf '%s\n' "$STDIN_DATA"
  fi
} >> "$LOG" 2>&1

"$SUP_DIR/.venv/bin/python" - "$HOST" "$PORT" "$STDIN_DATA" "$@" <<'PY' >> "$LOG" 2>&1 || true
import json
import sys
import urllib.request

host, port, stdin_data, *argv = sys.argv[1:]
payload = {"argv": argv, "stdin": stdin_data}
req = urllib.request.Request(
    f"http://{host}:{port}/hooks/codex-notify",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=3) as resp:
        print(f"[supervisor] {resp.status}")
except Exception as e:
    print(f"[supervisor] ERR {e}")
PY

if [ -n "$CHAIN" ] && [ -x "$CHAIN" ]; then
  if [ -n "$STDIN_DATA" ]; then
    printf '%s' "$STDIN_DATA" | "$CHAIN" "$@" >/dev/null 2>&1 &
  else
    "$CHAIN" "$@" >/dev/null 2>&1 &
  fi
fi

exit 0
