#!/usr/bin/env bash
# Vérification complète : backend (lint, format, types, couches, tests) puis frontend (lint, types, build).
# Renvoie 0 si tout passe. Usage : bash scripts/check.sh [backend|frontend]
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONIOENCODING=utf-8
cible="${1:-all}"

if [[ "$cible" == "all" || "$cible" == "backend" ]]; then
  echo "== backend"
  (
    cd backend
    if command -v uv >/dev/null 2>&1; then
      run() { uv run "$@"; }
    elif python -m uv --version >/dev/null 2>&1; then
      run() { python -m uv run "$@"; }
    elif [[ -x .venv/Scripts/python.exe ]]; then
      run() { local cmd="$1"; shift; ".venv/Scripts/${cmd}.exe" "$@"; }
    elif [[ -x .venv/bin/python ]]; then
      run() { local cmd="$1"; shift; ".venv/bin/${cmd}" "$@"; }
    else
      echo "Ni uv ni backend/.venv trouvé." >&2
      exit 1
    fi
    run ruff check . ../scripts
    run ruff format --check . ../scripts
    run mypy src tests scripts ../scripts
    run lint-imports
    run pytest -q --cov=docs_assistant --cov-fail-under=90
  )
fi

if [[ "$cible" == "all" || "$cible" == "frontend" ]]; then
  echo "== frontend"
  (
    cd frontend
    npm run --silent lint
    npx next typegen > /dev/null  # types de routes (LayoutProps...) attendus par tsc
    npx tsc --noEmit
    npx vitest run --reporter=dot
    npm run --silent build > /dev/null
  )
fi
echo "== check OK"
