# Carte des écrans et parcours

| Écran | URL | Ce qu'on y fait | Preuve automatique |
|---|---|---|---|
| Chat | `http://localhost:3000/` | Poser une question (ou cliquer un exemple) ; la réponse s'écrit en direct avec bouton « Arrêter » ; avertissements de vérification et de blocage LLM-Shield ; chaque `[n]` ouvre le passage source (panneau latéral sur bureau, tiroir sur mobile) et un lien vers le fichier d'origine. | `frontend/e2e/chat.spec.ts`, `frontend/src/lib/api.test.ts`, `frontend/src/lib/warnings.test.ts` |
| Documents | `http://localhost:3000/documents` | Liste paginée des documents indexés, filtre par titre, ajout d'un fichier (indexé tout de suite) et suppression (`DELETE /documents/{id}`). | `frontend/e2e/chat.spec.ts`, `backend/tests/test_security_hardening.py` |

API : `http://localhost:8000/docs` (masqué lorsque `DA_ENV=production`), sondes `/health` et `/ready`.

Lancer en local : `docker compose up -d db`, puis `cd backend && uv run docs-assistant serve`, puis `cd frontend && npm run dev`.
Lancer la pile complète Docker : `docker compose up --build`. Parcours navigateur : `cd frontend && npm run e2e` (Ollama doit tourner).
