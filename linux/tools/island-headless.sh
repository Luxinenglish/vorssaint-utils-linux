#!/usr/bin/env bash
# Load the Traykit Island extension in a GNOME Shell that runs off screen
# (headless, own HOME, private D-Bus) and save screenshots of it.
#   tools/island-headless.sh OUTDIR
# Nothing reaches the real desktop or the user's settings.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="$(realpath -m "${1:?usage: island-headless.sh OUTDIR}")"
command -v gnome-shell >/dev/null || { echo "gnome-shell is missing" >&2; exit 77; }
mkdir -p "$OUT"
rm -f -- "$OUT"/result "$OUT"/*.png "$OUT"/*.error
SANDBOX="$(mktemp -d)"
trap 'rm -rf -- "$SANDBOX"' EXIT
export HOME="$SANDBOX/home" XDG_CONFIG_HOME="$SANDBOX/home/.config" XDG_DATA_HOME="$SANDBOX/home/.local/share"
export XDG_CACHE_HOME="$SANDBOX/home/.cache" XDG_RUNTIME_DIR="$SANDBOX/run"
mkdir -p "$XDG_DATA_HOME/gnome-shell/extensions" "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
# Claude's usage, as Claude Code's status line saves it (resets in an hour)
mkdir -p "$XDG_CACHE_HOME/traykit"
printf '{"rate_limits":{"five_hour":{"used_percentage":42,"resets_at":%s}}}\n' "$(( $(date +%s) + 3600 ))" \
  > "$XDG_CACHE_HOME/traykit/claude-usage.json"
cp -r gnome-extension/traykit-island@luxinenglish.github.io "$XDG_DATA_HOME/gnome-shell/extensions/"
cp -r "tools/island-test/traykit-island-test@local" "$XDG_DATA_HOME/gnome-shell/extensions/"
unset DISPLAY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
export TRAYKIT_ISLAND_SHOTS="$OUT" GSETTINGS_BACKEND=keyfile
export TRAYKIT_ISLAND_PICTURE="$PWD/src/traykit/data/io.github.luxinenglish.Traykit.svg"

cat > "$SANDBOX/inner.sh" <<'INNER'
set -u
gsettings set org.gnome.shell enabled-extensions \
  "['traykit-island@luxinenglish.github.io', 'traykit-island-test@local']"
gsettings set org.gnome.shell disable-user-extensions false
gsettings set org.gnome.shell welcome-dialog-last-shown-version '999'
python3 "$PLAYER" "file://$ART" & player=$!
gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x720 \
  --wayland-display traykit-island-test >"$TRAYKIT_ISLAND_SHOTS/shell.log" 2>&1 & shell=$!
for _ in $(seq 180); do [[ -f "$TRAYKIT_ISLAND_SHOTS/result" ]] && break; sleep 0.5; done
kill "$shell" "$player" 2>/dev/null; wait "$shell" 2>/dev/null
INNER
export PLAYER="$PWD/tools/island-test/fake_player.py" ART="$PWD/src/traykit/data/io.github.luxinenglish.Traykit.svg"
dbus-run-session -- bash "$SANDBOX/inner.sh" 2>"$OUT/session.log" || true
if [[ ! -f "$OUT/result" ]] && grep -q "Execution of main.js threw exception" "$OUT/shell.log" \
    && ! grep -q "traykit-island@" "$OUT/shell.log"; then
  # GNOME Shell itself could not start here (typically no logind or system bus,
  # as in a container), before any extension was loaded: not the island's fault.
  echo "GNOME Shell cannot start in this environment; island test skipped" >&2
  exit 77
fi
cat "$OUT/result" 2>/dev/null || { echo "no result; see $OUT/shell.log" >&2; exit 1; }
echo
if grep -E "JS ERROR|Gjs-CRITICAL|traykit-island@" "$OUT/shell.log" | grep -v "Using Wayland"; then
  echo "island: errors in the shell log" >&2
  exit 1
fi
[[ "$(cat "$OUT/result")" == OK ]]
