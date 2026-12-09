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
    command -v uv >/dev/null || uv() { python -m uv "$@"; }
    uv run ruff check . ../scripts
    uv run ruff format --check . ../scripts
    uv run mypy src tests scripts ../scripts
    uv run lint-imports
    uv run pytest -q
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
