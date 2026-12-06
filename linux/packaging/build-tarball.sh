#!/usr/bin/env bash
# Build dist/traykit-<version>.tar.gz: the sources plus install.sh, for any distribution.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import traykit; print(traykit.__version__)')"
mkdir -p dist
NAME="traykit-$VERSION"
tar --exclude=__pycache__ --exclude='*.egg-info' --transform "s|^|$NAME/|" \
  -czf "dist/$NAME.tar.gz" README.md CHANGELOG.md pyproject.toml src packaging tools gnome-extension
echo "dist/$NAME.tar.gz"
# A zip in the layout extensions.gnome.org and `gnome-extensions install` expect.
(cd gnome-extension/traykit-island@luxinenglish.github.io && \
  zip -q -r -X "../../dist/traykit-island@luxinenglish.github.io.shell-extension.zip" .)
echo "dist/traykit-island@luxinenglish.github.io.shell-extension.zip"
