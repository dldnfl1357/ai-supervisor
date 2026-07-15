#!/bin/bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-path>"
  echo "  e.g. $0 ~/projects/myapp"
  exit 1
fi

PROJECT_PATH="$1"
SUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ ! -d "$PROJECT_PATH" ]; then
  echo "project path not found: $PROJECT_PATH"
  exit 1
fi

mkdir -p "$PROJECT_PATH/.claude"
SETTINGS="$PROJECT_PATH/.claude/settings.json"

if [ ! -f "$SETTINGS" ]; then
  echo '{}' > "$SETTINGS"
fi

python3 - "$SETTINGS" "$SUP_DIR" <<'PY'
import json
import sys

settings_path, sup_dir = sys.argv[1], sys.argv[2]
with open(settings_path) as f:
    s = json.load(f)

s.setdefault("hooks", {})
for event, script in [("Notification", "notification.sh"), ("Stop", "stop.sh")]:
    s["hooks"][event] = [{
        "matcher": "",
        "hooks": [{"type": "command", "command": f"{sup_dir}/hooks/{script}"}],
    }]

with open(settings_path, "w") as f:
    json.dump(s, f, indent=2)
    f.write("\n")

print(f"installed Notification+Stop hooks -> {settings_path}")
PY
