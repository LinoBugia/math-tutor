#!/usr/bin/env bash
# Starts the Tutor Intelligence Host with the operator's defaults (order 54b).
#
# The steps docs/betrieb.md §4.1 lists one by one, in this order:
#
#   1. the Python of the environment of docs/betrieb.md §0: .venv next to this
#      script, one per clone or worktree;
#   2. the keys from ONE file outside the source tree, if it exists:
#      $HOME/.tutor-intelligence-host/secrets — lines NAME=value, as in
#      docs/betrieb.md §2 (b);
#   3. defaults for the database path and the three ports, each only if it is
#      not set already: an environment exported before this script wins;
#   4. python -m tools.datenbank stand --strict — a finding stops here, and the
#      last line names the next command (for example migrieren);
#   5. exec python -m app.server — the host replaces this script, so Ctrl-C
#      reaches it directly.
#
# This file holds no secret and reads no file but the one of step 2.
set -euo pipefail

cd "$(dirname "$0")"

python="$PWD/.venv/bin/python"
if [ ! -x "$python" ]; then
  echo "No Python at $python. Once per clone or worktree, in this folder (docs/betrieb.md §0):" >&2
  echo "  uv sync --frozen --all-groups --python 3.12" >&2
  exit 1
fi

secrets="$HOME/.tutor-intelligence-host/secrets"
if [ -f "$secrets" ]; then
  set -a
  # shellcheck source=/dev/null
  . "$secrets"
  set +a
else
  echo "No file $secrets — keys come from the environment or the console (docs/betrieb.md §2)."
fi

: "${TIH_DB_PATH:=$HOME/.tutor-intelligence-host/tih.sqlite3}"
: "${TIH_HOST:=127.0.0.1}"
: "${TIH_PORT:=8080}"
: "${TIH_PUBLIC_HOST:=127.0.0.1}"
: "${TIH_PUBLIC_PORT:=8081}"
: "${TIH_ADMIN_PORT:=8082}"
export TIH_DB_PATH TIH_HOST TIH_PORT TIH_PUBLIC_HOST TIH_PUBLIC_PORT TIH_ADMIN_PORT

if ! check="$("$python" -m tools.datenbank stand --strict 2>&1)"; then
  echo "Not started — the database is not ready. What python -m tools.datenbank stand says:" >&2
  printf '%s\n' "$check" >&2
  exit 1
fi

exec "$python" -m app.server
