#!/usr/bin/env bash
# Install Traykit for the current user (default) or system-wide (--system, as root).
#   packaging/install.sh            -> ~/.local
#   sudo packaging/install.sh --system
#   packaging/install.sh --autostart   (also start in the tray at login)
#   packaging/install.sh --uninstall [--system]
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."

PREFIX="$HOME/.local"
UNINSTALL=0
AUTOSTART=0
for arg in "$@"; do
  case "$arg" in
    --system) PREFIX=/usr/local ;;
    --prefix=*) PREFIX="${arg#--prefix=}" ;;
    --uninstall) UNINSTALL=1 ;;
    --autostart) AUTOSTART=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

APP_ID=io.github.luxinenglish.Traykit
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
ISLAND=traykit-island@luxinenglish.github.io
LIB="$PREFIX/lib/traykit"
SHARE="$PREFIX/share"

if [[ $UNINSTALL == 1 ]]; then
  rm -rf -- "$LIB"
  rm -f -- "$PREFIX/bin/traykit" "$SHARE/applications/$APP_ID.desktop" \
    "$SHARE/icons/hicolor/scalable/apps/$APP_ID.svg" \
    "$SHARE/icons/hicolor/symbolic/apps/traykit-symbolic.svg" \
    "$SHARE/metainfo/$APP_ID.metainfo.xml" \
    "$SHARE/gnome-shell/extensions/$ISLAND/"* \
    "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$APP_ID.desktop"
  rmdir "$SHARE/gnome-shell/extensions/$ISLAND" 2>/dev/null || true
  echo "Traykit removed from $PREFIX (your settings in ~/.config/traykit are kept)."
  exit 0
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 10):
    sys.exit("Traykit needs Python 3.10 or newer")
try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
except (ImportError, ValueError) as exc:
    print(f"warning: {exc}. Install python3-gi, gir1.2-gtk-4.0 and gir1.2-adw-1 for the window.",
          file=sys.stderr)
PY

install -d "$LIB" "$PREFIX/bin" "$SHARE/applications" "$SHARE/icons/hicolor/scalable/apps" \
  "$SHARE/icons/hicolor/symbolic/apps" "$SHARE/metainfo"
rm -rf -- "$LIB/traykit"
cp -r src/traykit "$LIB/traykit"
find "$LIB" -name __pycache__ -type d -prune -exec rm -rf {} +

cat > "$PREFIX/bin/traykit" <<SH
#!/bin/sh
exec python3 -c 'import sys; sys.path.insert(0, "$LIB"); from traykit.cli import main; sys.exit(main())' "\$@"
SH
chmod 755 "$PREFIX/bin/traykit"

sed "s|^Exec=traykit|Exec=$PREFIX/bin/traykit|" packaging/$APP_ID.desktop > "$SHARE/applications/$APP_ID.desktop"
install -m 644 src/traykit/data/$APP_ID.svg "$SHARE/icons/hicolor/scalable/apps/"
install -m 644 src/traykit/data/traykit-symbolic.svg "$SHARE/icons/hicolor/symbolic/apps/"
install -m 644 packaging/$APP_ID.metainfo.xml "$SHARE/metainfo/"
install -d "$SHARE/gnome-shell/extensions/$ISLAND"
install -m 644 gnome-extension/$ISLAND/* "$SHARE/gnome-shell/extensions/$ISLAND/"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$SHARE/applications" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$SHARE/icons/hicolor" || true

if [[ $AUTOSTART == 1 ]]; then
  mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
  sed "s|^Exec=traykit|Exec=$PREFIX/bin/traykit|" packaging/traykit-autostart.desktop \
    > "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$APP_ID.desktop"
fi
echo "Traykit installed in $PREFIX. Start it from the app menu or run: traykit"
if command -v gnome-shell >/dev/null; then
  # A shell that already runs the island picks up the new code when the
  # extension is turned off and on; no need to log out.
  if [[ $PREFIX == "$HOME/.local" ]] && gnome-extensions info "$ISLAND" 2>/dev/null | grep -q "State: ACTIVE"; then
    restart_island "$ISLAND" && echo "GNOME island reloaded." || true
  else
    echo "GNOME island: log out and back in once, then run: gnome-extensions enable $ISLAND"
  fi
fi
