#!/bin/bash
# Point ~/.codex/config.toml `notify` at our wrapper.
# Preserves any other config keys. Idempotent.
set -euo pipefail

SUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="$HOME/.codex/config.toml"
WRAPPER="$SUP_DIR/hooks/codex_notify.sh"

if [ ! -f "$CONFIG" ]; then
  echo "no config found: $CONFIG"
  exit 1
fi

if [ ! -x "$WRAPPER" ]; then
  echo "wrapper missing or not executable: $WRAPPER"
  exit 1
fi

# Backup once.
if [ ! -f "$CONFIG.bak" ]; then
  cp "$CONFIG" "$CONFIG.bak"
  echo "backup: $CONFIG.bak"
fi

# Rewrite the notify line(s). We preserve everything else verbatim.
"$SUP_DIR/.venv/bin/python" - "$CONFIG" "$WRAPPER" <<'PY'
import re
import sys
from pathlib import Path

config_path, wrapper = sys.argv[1], sys.argv[2]
text = Path(config_path).read_text()

new_line = f'notify = ["{wrapper}", "turn-ended"]'
pattern = re.compile(r'^\s*notify\s*=.*$', re.MULTILINE)

if pattern.search(text):
    new_text, n = pattern.subn(new_line, text, count=1)
    print(f"replaced {n} notify line(s)")
else:
    # Insert near the top (after any leading blank/comment lines).
    lines = text.splitlines()
    insert_at = 0
    for i, ln in enumerate(lines):
        if ln.strip() == "" or ln.lstrip().startswith("#"):
            continue
        if "=" in ln and not ln.lstrip().startswith("["):
            insert_at = i
            break
        insert_at = i
        break
    lines.insert(insert_at, new_line)
    new_text = "\n".join(lines) + ("" if text.endswith("\n") else "\n")
    print("inserted new notify line")

Path(config_path).write_text(new_text)
PY

echo "---"
grep -n "^notify" "$CONFIG" || echo "(no notify line found — inspect $CONFIG)"
echo "---"
echo "wrapper -> $WRAPPER"
echo "restore original: cp '$CONFIG.bak' '$CONFIG'"
