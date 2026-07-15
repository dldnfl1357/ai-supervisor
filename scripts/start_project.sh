#!/bin/bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-name>"
  exit 1
fi

PROJECT="$1"
SUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$SUP_DIR/.venv/bin/python"

read -r CWD SESSION RUNNER <<< "$("$PYTHON" - "$SUP_DIR/config/projects.yml" "$PROJECT" <<'PY'
import sys
import yaml

with open(sys.argv[1]) as f:
    data = yaml.safe_load(f)
name = sys.argv[2]
for p in data.get("projects", []):
    if p["name"] == name:
        print(p["path"], p["tmux_session"], p.get("runner", "claude"))
        sys.exit(0)
sys.exit(1)
PY
)"

if [ -z "${CWD:-}" ]; then
  echo "unknown project: $PROJECT (add to config/projects.yml)"
  exit 1
fi

if [ ! -d "$CWD" ]; then
  echo "project path missing: $CWD"
  exit 1
fi

case "$RUNNER" in
  claude) BIN="claude" ;;
  codex)  BIN="codex" ;;
  *)      echo "unknown runner: $RUNNER"; exit 1 ;;
esac

if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "tmux session '$SESSION' already exists"
  echo "attach: tmux attach -t $SESSION"
  exit 0
fi

tmux new-session -d -s "$SESSION" -c "$CWD"
tmux send-keys -t "$SESSION" "$BIN" Enter

echo "started tmux '$SESSION' at $CWD with runner=$RUNNER ($BIN)"
echo "attach: tmux attach -t $SESSION"
