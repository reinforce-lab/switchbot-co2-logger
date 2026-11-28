#!/bin/zsh
# Stop the LaunchAgent and remove it so it no longer starts at login.
# Your CSV (~/co2-log.csv by default) is left untouched.
set -euo pipefail

LABEL=com.reinforcelab.switchbot-co2
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$DEST"
echo "Removed $LABEL"
