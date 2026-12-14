#!/usr/bin/env bash
# Wrapper cómodo para el runner Python.
#   ./pruebas-carga/runner.sh -s 01 -m baseline -r 3
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$SCRIPT_DIR/runner.py" "$@"
