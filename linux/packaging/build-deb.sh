#!/usr/bin/env bash
# Build dist/traykit_<version>_all.deb without any Debian helper beyond dpkg-deb.
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import traykit; print(traykit.__version__)')"
APP_ID=io.github.luxinenglish.Traykit
ROOT="$(mktemp -d)"
trap 'rm -rf -- "$ROOT"' EXIT

./packaging/install.sh --prefix="$ROOT/usr" >/dev/null
# The launcher must point at the installed location, not the staging folder.
sed -i "s|$ROOT/usr|/usr|g" "$ROOT/usr/bin/traykit" "$ROOT/usr/share/applications/$APP_ID.desktop"
install -d "$ROOT/etc/xdg/autostart" "$ROOT/usr/share/doc/traykit" "$ROOT/DEBIAN"
sed "s|^Exec=traykit|Exec=/usr/bin/traykit|" packaging/traykit-autostart.desktop > "$ROOT/etc/xdg/autostart/$APP_ID.desktop"
install -m 644 ../LICENSE "$ROOT/usr/share/doc/traykit/copyright"
install -m 644 README.md "$ROOT/usr/share/doc/traykit/README.md"

SIZE="$(du -sk "$ROOT/usr" "$ROOT/etc" | awk '{s+=$1} END {print s}')"
cat > "$ROOT/DEBIAN/control" <<CTL
Package: traykit
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), pulseaudio-utils, iproute2, systemd
Recommends: xclip | wl-clipboard
Suggests: gnome-shell-extension-appindicator
Maintainer: Traykit contributors <noreply@github.com>
Homepage: https://github.com/Luxinenglish/vorssaint-utils-linux
Description: Linux utilities behind one tray icon
 Per-app volume and output routing, a system monitor, clipboard history,
 text snippets, keep awake, a port manager, a process killer, a cache cleaner
 and a link tracker remover. An unofficial Linux port based on the Vorssaint
 source code, not affiliated with the Vorssaint project.
CTL
find "$ROOT" -type d -exec chmod 755 {} +
mkdir -p dist
dpkg-deb --root-owner-group --build "$ROOT" "dist/traykit_${VERSION}_all.deb" >/dev/null
echo "dist/traykit_${VERSION}_all.deb"
