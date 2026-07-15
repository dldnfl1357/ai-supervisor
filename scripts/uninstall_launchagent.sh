#!/bin/bash
set -euo pipefail

LABEL="${AI_SUPERVISOR_LABEL:-${LABEL:-com.$USER.ai-supervisor}}"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [ ! -f "$DEST" ]; then
  echo "not installed: $DEST"
  exit 0
fi

launchctl bootout "gui/$UID" "$DEST" 2>/dev/null || launchctl unload "$DEST" 2>/dev/null || true
rm -f "$DEST"
echo "uninstalled: $DEST"
