#!/bin/bash
set -euo pipefail

SUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="${AI_SUPERVISOR_LABEL:-com.$USER.ai-supervisor}"
TEMPLATE="$SUP_DIR/launchd/ai-supervisor.plist.template"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

mkdir -p "$HOME/Library/LaunchAgents" "$SUP_DIR/logs"

# Render template with real paths.
SUP_DIR_ESC="${SUP_DIR//\//\\/}"
sed -e "s/__LABEL__/$LABEL/g" \
    -e "s/__SUP_DIR__/$SUP_DIR_ESC/g" \
    "$TEMPLATE" > "$DEST"
echo "wrote: $DEST"

# Unload existing (best effort).
if launchctl print "gui/$UID/$LABEL" &>/dev/null; then
  echo "unloading existing agent…"
  launchctl bootout "gui/$UID" "$DEST" 2>/dev/null || launchctl unload "$DEST" 2>/dev/null || true
fi

# Load.
if launchctl bootstrap "gui/$UID" "$DEST" 2>/dev/null; then
  echo "bootstrapped via launchctl bootstrap"
else
  launchctl load "$DEST"
  echo "loaded via launchctl load (legacy)"
fi

launchctl kickstart -k "gui/$UID/$LABEL" 2>/dev/null || true

sleep 2
echo "---"
launchctl print "gui/$UID/$LABEL" | grep -E "state|pid|last exit code" | head -5 || true
echo "---"
echo "logs: $SUP_DIR/logs/supervisor.err.log"
echo "health: curl http://127.0.0.1:8765/health"
echo "uninstall: LABEL=$LABEL scripts/uninstall_launchagent.sh"
