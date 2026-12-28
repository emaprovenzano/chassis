#!/usr/bin/env bash
# Build the chassis UI and copy it into the package (src/chassis/static/).
#
#   scripts/build-ui.sh [path-to-frontend]     (default: ../frontend)
set -euo pipefail

usage() { sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'; }
case "${1:-}" in -h | --help) usage; exit 0 ;; esac
[ "$#" -le 1 ] || { usage >&2; exit 2; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FE="$(cd "${1:-$HERE/../frontend}" && pwd)"
DEST="$HERE/src/chassis/static"

cd "$FE"
# Install when node_modules is missing or older than the lockfile (npm ci writes
# node_modules/.package-lock.json): a pull that adds a dependency would fail the build otherwise.
if [ ! -f node_modules/.package-lock.json ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  npm ci --no-audit --no-fund
fi
npm run build --silent

rm -rf "$DEST"
mkdir -p "$DEST"
cp -r dist/. "$DEST/"
echo "build-ui: UI copied to $DEST"
