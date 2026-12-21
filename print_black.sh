#!/usr/bin/env bash
# Arguments are passed as data, never evaluated as shell commands.
set -euo pipefail
script_dir="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -f "$script_dir/venv/bin/activate" ]]; then
  printf '%s\n' 'Missing venv. Create it and install requirements as described in README.md.' >&2
  exit 2
fi
source "$script_dir/venv/bin/activate"
exec "$script_dir/venv/bin/python" "$script_dir/print_black_cli.py" "$@"
