#!/usr/bin/env bash
# Build dist/traykit-<version>.tar.gz: the sources plus install.sh, for any distribution.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import traykit; print(traykit.__version__)')"
mkdir -p dist
NAME="traykit-$VERSION"
tar --exclude=__pycache__ --exclude='*.egg-info' --transform "s|^|$NAME/|" \
  -czf "dist/$NAME.tar.gz" README.md pyproject.toml src packaging tools
echo "dist/$NAME.tar.gz"
