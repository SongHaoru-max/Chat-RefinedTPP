#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python tools/bootstrap.py backup "$@"
fi
if [ -n "${REFINEDTPP_PYTHON:-}" ]; then
  exec "$REFINEDTPP_PYTHON" tools/bootstrap.py backup "$@"
fi
if command -v python3 >/dev/null 2>&1; then
  exec python3 tools/bootstrap.py backup "$@"
fi
echo 'Install Python 3.12 or newer, then run bash setup.sh.' >&2
exit 1
