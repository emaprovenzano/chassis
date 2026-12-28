#!/usr/bin/env bash
# Three synthetic projects under e2e/.tmp (never the real ones), each initialised by hand: a
# `.chassis/chassis.toml` is all the server needs, and no `chassis init` touches a real repo.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$HERE/.tmp"
ROOT="$TMP/projects"
rm -rf "$ROOT"
mkdir -p "$ROOT"
PATHS=()
# A fixed id per project: the server keeps each project's state under its id, so a helper can
# write a run before the project is registered and still land where the server will read it.
uuid_for() {
  case "$1" in
    alpha) echo "a1a1a1a1-0000-4000-8000-00000000000a" ;;
    beta) echo "b2b2b2b2-0000-4000-8000-00000000000b" ;;
    gamma) echo "c3c3c3c3-0000-4000-8000-00000000000c" ;;
  esac
}

for name in alpha beta gamma; do
  dir="$ROOT/$name"
  mkdir -p "$dir/.chassis/memory" "$dir/.chassis/runs"
  cat > "$dir/.chassis/chassis.toml" <<TOML
[project]
id = "$(uuid_for "$name")"
name = "$name"

[appearance]
project_color = "#f2b04c"
TOML
  printf '# Memory\n\n- the %s project [stated]\n' "$name" > "$dir/.chassis/memory/MEMORY.md"
  printf -- '- project.md [stated]\n' > "$dir/.chassis/memory/project.md"
  printf 'hello from %s\n' "$name" > "$dir/README.md"
  PATHS+=("\"$dir\"")
done
printf '{\n  "root": "%s",\n  "projects": [%s]\n}\n' "$ROOT" "$(IFS=,; echo "${PATHS[*]}")" > "$TMP/projects.json"
echo "e2e: three synthetic projects in $ROOT"
