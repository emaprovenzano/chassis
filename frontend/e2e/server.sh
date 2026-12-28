#!/usr/bin/env bash
# The server the e2e suite talks to: its own XDG dirs, its own port, a UI build in e2e/.tmp/dist.
# Nothing here reads or writes the real ~/.config/chassis, ~/.local/state/chassis or the
# real keyring: CHASSIS_TEST_ROOT and the guard in the backend enforce it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FE="$(cd "$HERE/.." && pwd)"
BE="$(cd "$FE/../backend" && pwd)"
TMP="$HERE/.tmp"
PORT="${CHASSIS_E2E_PORT:-8899}"

mkdir -p "$TMP/config" "$TMP/state" "$TMP/data" "$TMP/home" "$TMP/dist"
if [ "${E2E_KEEP:-0}" != "1" ]; then
  # A fresh run: its own registry, its own sessions, its own temp projects. The data folder holds
  # the ACP adapters chassis downloads once: it stays, so a run never downloads them again and a
  # concurrent install cannot make the wipe fail (a half-removed tree aborted the server).
  rm -rf "$TMP/config" "$TMP/state" "$TMP/home"
  mkdir -p "$TMP/config" "$TMP/state" "$TMP/data" "$TMP/home"
  bash "$HERE/projects.sh"
else
  echo "e2e: keeping the state of the previous run (E2E_KEEP=1)"
fi

export XDG_CONFIG_HOME="$TMP/config"
export XDG_STATE_HOME="$TMP/state"
export XDG_DATA_HOME="$TMP/data"
export CHASSIS_UI_DIR="$TMP/dist"
# every path chassis reads or writes under the user's home points into $TMP, and the
# keyring is an in-memory backend (never the real Secret Service). The server refuses to start if
# one of them still resolves to the user's real files.
export CHASSIS_TEST_ROOT="$TMP"
export CHASSIS_KEYRING="memory"
# A fake variable for the wizard's "environment variable" path: a name, never a real key.
export E2E_GATEWAY_KEY="e2e-not-a-real-key"

if [ "${E2E_SKIP_BUILD:-0}" != "1" ] || [ ! -f "$TMP/dist/index.html" ]; then
  echo "e2e: building the UI into $TMP/dist"
  (cd "$FE" && npx vite build --outDir "$TMP/dist" --emptyOutDir --logLevel warn >/dev/null)
fi

# The server's own home, empty: the folder picker's "Other projects" reads ~/.claude, and git and
# the agents look in the home. uv keeps its cache and its Pythons under the real home, so it is told
# where they are before the home moves. `uv cache dir` colours its answer on a terminal: without
# stripping it, the value becomes a folder named after the escape codes inside the repo.
uv_path() {
  NO_COLOR=1 "$@" | sed 's/\x1b\[[0-9;]*m//g'
}
export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv_path uv cache dir)}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$(uv_path uv python dir)}"
export HOME="$TMP/home"

echo "e2e: serving on $PORT"
cd "$BE"
exec uv run chassis serve --port "$PORT" --log quiet
