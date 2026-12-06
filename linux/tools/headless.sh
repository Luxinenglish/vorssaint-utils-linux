#!/usr/bin/env bash
# Run a command against a virtual GTK display and a private D-Bus session, so
# nothing appears on the real desktop: no window, no tray icon, no notification.
#   tools/headless.sh python3 tests/gui_smoke.py OUTDIR
set -euo pipefail
command -v gtk4-broadwayd >/dev/null || { echo "gtk4-broadwayd is missing" >&2; exit 77; }
command -v dbus-run-session >/dev/null || { echo "dbus-run-session is missing" >&2; exit 77; }

display=":$(( 40 + RANDOM % 50 ))"
unset WAYLAND_DISPLAY DISPLAY
export GDK_BACKEND=broadway BROADWAY_DISPLAY="$display" GSK_RENDERER=cairo
export NO_AT_BRIDGE=1 GTK_A11Y=none
gtk4-broadwayd "$display" >/dev/null 2>&1 &
broadway=$!
trap 'kill "$broadway" 2>/dev/null || true' EXIT
for _ in $(seq 50); do
  [[ -S "${XDG_RUNTIME_DIR:-/tmp}/broadway${display#:}.socket" ]] && break
  sleep 0.1
done
dbus-run-session -- "$@"
