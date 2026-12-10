# DocsAssistant — Interface web

Interface Next.js 16 / React 19 / Tailwind CSS 4 pour le chat RAG sourcé et la gestion des documents.

## Commandes

```bash
npm ci
npm run dev       # http://localhost:3000
npm run lint      # ESLint
npm run test      # Tests unitaires Vitest
npm run build     # Build de production (standalone)
npm run e2e       # Parcours Playwright (API + front + Ollama lancés)
```

## Variables d'environnement

- `DA_API_URL` (serveur) : URL de l'API FastAPI jointe par le proxy BFF `/api/proxy/*` (par défaut `http://localhost:8000`).
- `DA_API_KEY` / `DA_ADMIN_API_KEY` (serveur uniquement, jamais exposées au navigateur) : clés Bearer ajoutées par le proxy BFF lorsque l'authentification est activée.
- `NEXT_PUBLIC_API_URL` (optionnel) : préfixe API côté navigateur (par défaut `/api/proxy`).
