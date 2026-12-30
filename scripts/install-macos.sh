#!/usr/bin/env bash
# Install Folio as a macOS LaunchAgent: starts at login, restarts if it crashes.
#   ./scripts/install-macos.sh            install / update
#   ./scripts/install-macos.sh uninstall  remove the LaunchAgent (keeps your data)
set -euo pipefail

LABEL="com.folio.journal"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
VENV="$REPO/.venv"

if [[ "${1:-}" == "uninstall" ]]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Folio LaunchAgent removed. Your data in $REPO/data is untouched."
  exit 0
fi

PY="${PYTHON:-python3}"
"$PY" -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ required"'

[[ -d "$VENV" ]] || "$PY" -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -e "$REPO"

[[ -f "$REPO/.env" ]] || cp "$REPO/.env.example" "$REPO/.env"
mkdir -p "$REPO/data" "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$VENV/bin/folio</string></array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$REPO/data/folio.log</string>
  <key>StandardErrorPath</key><string>$REPO/data/folio.log</string>
</dict>
</plist>
PLIST

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
# bootout can return before the old service has stopped; starting the new one too
# early fails with "Bootstrap failed: 5: Input/output error".
for _ in {1..60}; do
  launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || break
  sleep 0.5
done
launchctl bootstrap "gui/$(id -u)" "$PLIST"

PORT="$(grep -E '^PORT=' "$REPO/.env" | cut -d= -f2 || true)"
echo "Folio is running → http://127.0.0.1:${PORT:-8765}"
echo "Logs: $REPO/data/folio.log   ·   Config: $REPO/.env (re-run this script after editing)"
