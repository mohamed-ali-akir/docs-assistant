# DocsAssistant

RAG sur les documents d'une entreprise. Plan et jalons : SPEC.md. Notes pédagogiques : APPRENDRE.md.

## Commandes (depuis la racine, Git Bash)

- Base : `docker compose up -d db` (Postgres + pgvector sur le port 5433 ; bases `docs_assistant` et `docs_assistant_test`). Docker n'est pas dans le PATH de Git Bash : `export PATH="$PATH:/c/Program Files/Docker/Docker/resources/bin"`.
- Backend : `cd backend && python -m uv sync` ; `uv` s'appelle toujours `python -m uv`.
- Migrations : `cd backend && python -m uv run alembic upgrade head` (la base de test est migrée automatiquement par `tests/conftest.py`).
- API : `cd backend && python -m uv run docs-assistant serve`.
- Front : `cd frontend && npm run dev` (http://localhost:3000).
- Vérifier tout : `bash scripts/check.sh` (ou `backend` / `frontend`).
- Piloter le produit : `python scripts/pilote.py health` ou `ask "question"` ; parcours navigateur : `cd frontend && npm run e2e` (API + front + Ollama lancés). Écrans : docs/feature-map.md.
- Évaluer : `cd backend && python -m uv run docs-assistant eval` (passe complète, ~20 min, écrit `eval/rapport.md`, code 1 si un seuil manque) ; `--retrieval-only` pour la recherche seule (quelques secondes) ; `ablation` compare les variantes de la recherche (`eval/ablation.md`).

## Conventions

- Couches imposées par import-linter : `api|cli > services > storage|providers > core`. `core` est pur (ni base ni réseau) : la logique testable va là.
- Les tests utilisent les faux fournisseurs (`DA_PROVIDER=fake`) ; un test qui appelle Ollama porte `@pytest.mark.ollama`, un test qui touche Postgres porte `@pytest.mark.db`.
- Toute modification de table passe par une migration Alembic écrite à la main dans `backend/alembic/versions/`.
- Front : Next.js 16, API différente de celle que tu connais. Lire le guide dans `frontend/node_modules/next/dist/docs/` avant d'écrire du code Next.
- Commits sans aucune mention d'IA (hooks git globaux).
