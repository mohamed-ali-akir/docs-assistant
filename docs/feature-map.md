# Carte des écrans et parcours

| Écran | URL | Ce qu'on y fait | Preuve automatique |
|---|---|---|---|
| Chat | `http://localhost:3000/` | Poser une question (ou cliquer un exemple) ; la réponse s'écrit en direct ; chaque `[n]` ouvre à droite le passage source (document, page, section, extrait) et un lien vers le fichier d'origine. | `frontend/e2e/chat.spec.ts` : réponse sourcée, refus hors corpus |
| Documents | `http://localhost:3000/documents` | Liste paginée des documents indexés, filtre par titre, ajout d'un fichier (indexé tout de suite). | `frontend/e2e/chat.spec.ts` : liste et filtre |

API : `http://localhost:8000/docs` (Swagger généré par FastAPI).

Lancer le tout : `docker compose up -d db`, puis `cd backend && python -m uv run docs-assistant serve`, puis `cd frontend && npm run dev`. Parcours navigateur : `cd frontend && npm run e2e` (Ollama doit tourner).
