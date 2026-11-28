#!/bin/zsh
# Install (or reinstall) the LaunchAgent that runs switchbot_co2_log.py at login.
#
#   scripts/install-launchagent.sh            # install and start
#   scripts/install-launchagent.sh --print    # only print the generated plist
#
# Environment:
#   CO2_LOG_OUT   CSV path (default: ~/co2-log.csv)
#   UV            uv binary to run (default: first `uv` on PATH). macOS ties the
#                 Bluetooth permission to this binary, so changing it re-prompts.
set -euo pipefail

LABEL=com.reinforcelab.switchbot-co2
REPO_DIR=${0:A:h:h}
TEMPLATE="$REPO_DIR/launchd/$LABEL.plist.template"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
OUT=${CO2_LOG_OUT:-$HOME/co2-log.csv}
UV=${UV:-$(command -v uv || true)}

if [[ -z "$UV" ]]; then
  echo "uv not found. Install it first: brew install uv" >&2
  exit 1
fi

render() {
  sed -e "s|__UV__|$UV|g" \
      -e "s|__OUT__|$OUT|g" \
      -e "s|__REPO__|$REPO_DIR|g" \
      -e "s|__HOME__|$HOME|g" \
      "$TEMPLATE"
}

if [[ "${1:-}" == "--print" ]]; then
  render
  exit 0
fi

mkdir -p "$HOME/Library/LaunchAgents"
render > "$DEST"
plutil -lint "$DEST" >/dev/null
# A quarantined plist makes `launchctl bootstrap` fail with "5: Input/output error".
xattr -d com.apple.quarantine "$DEST" 2>/dev/null || true

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DEST"

echo "Installed $DEST"
echo "Writing to: $OUT"
echo "Log:        ~/Library/Logs/switchbot-co2.log"
echo "If macOS asks whether \"uv\" may use Bluetooth, allow it."
