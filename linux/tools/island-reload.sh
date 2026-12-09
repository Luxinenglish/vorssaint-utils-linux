#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copy the island into your GNOME extensions and run the new code at once,
# without logging out. Only a change to extension.js (the small loader) still
# needs a new session.
set -euo pipefail
cd "$(dirname "$0")/.."
UUID=traykit-island@luxinenglish.github.io
restart_island() {
  # Turn the island off and on; check it really came back, and try once more if not.
  local try
  for try in 1 2; do
    gnome-extensions disable "$1" || true
    sleep 1
    gnome-extensions enable "$1" || true
    sleep 1
    if gnome-extensions info "$1" 2>/dev/null | grep -q "State: ACTIVE"; then
      return 0
    fi
  done
  echo "The island did not come back on; run: gnome-extensions enable $1" >&2
  return 1
}
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$UUID"
install -d "$DEST"
install -m 644 gnome-extension/$UUID/* "$DEST/"
if gnome-extensions info "$UUID" 2>/dev/null | grep -q "State: ACTIVE"; then
  restart_island "$UUID" && echo "Island reloaded."
else
  echo "Island copied. GNOME Shell does not run it yet: log out and back in once, then:"
  echo "  gnome-extensions enable $UUID"
fi
