#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 &>/dev/null; then
    exec python3 "${SCRIPT_DIR}/verify_network.py" "$@"
elif command -v python &>/dev/null; then
    exec python "${SCRIPT_DIR}/verify_network.py" "$@"
else
    echo "Error: Python no encontrado en PATH para ejecutar verify_network.py" >&2
    exit 1
fi
