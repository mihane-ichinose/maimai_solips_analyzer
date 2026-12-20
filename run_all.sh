#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"

if [[ ! -x "$VENV_PYTHON" ]]; then
    printf 'Virtual environment Python not found: %s\n' "$VENV_PYTHON" >&2
    printf 'Create it and install requirements before running this script.\n' >&2
    exit 1
fi

cd "$PROJECT_DIR"

"$VENV_PYTHON" scripts/refresh_solips_cookie.py
unset SOLIPS_COOKIE

"$VENV_PYTHON" scripts/fetch_playlog.py
"$VENV_PYTHON" scripts/enrich_playlog.py
"$VENV_PYTHON" scripts/enrich_b50.py

exec "$VENV_PYTHON" -m streamlit run scripts/dashboard.py
