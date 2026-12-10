# Spécification et décisions d'architecture — DocsAssistant

## Objectif

Assistant RAG local qui répond aux questions sur les documents internes d'une entreprise (des centaines à des milliers de fichiers), avec une réponse générée à partir des documents indexés et des citations pointant vers le document, la page ou la section et l'extrait source.

## Cas d'usage

- Un utilisateur pose une question en langage naturel (« What's our refund policy? », « Combien de jours de télétravail ? ») et obtient une réponse courte en streaming avec des citations cliquables `[1]`, `[2]`.
- Un clic sur une citation ouvre le passage source : nom du document, page ou section, extrait et lien vers le fichier d'origine.
- Si les documents ne contiennent pas la réponse, l'assistant refuse au lieu d'inventer.
- Un administrateur ajoute, filtre ou supprime des documents (upload web ou dossier CLI).
- Un banc d'évaluation reproductible mesure la recherche (`hit@k`, `MRR@k`, ablation) et la génération (précision des citations, rappel des faits, refus).

## Périmètre

Inclus :
- Ingestion PDF, DOCX, Markdown, HTML et TXT ; découpage en passages avec métadonnées (page, titre de section).
- Déduplication par empreinte SHA-256 ; réindexation idempotente d'un document modifié ; suppression par API (`DELETE /documents/{id}`) et CLI (`docs-assistant delete`).
- Embeddings (`bge-m3`, 1024 dimensions) et stockage dans PostgreSQL 17 + pgvector (index HNSW).
- Recherche hybride : vecteurs + plein texte Postgres pondéré par IDF (BM25), fusion Reciprocal Rank Fusion (RRF).
- Génération en streaming SSE avec Ollama (`qwen2.5:7b`) ou proxy compatible `/api/chat` / `/v1/chat/completions` (dont **LLM-Shield** en drop-in).
- Contrôles post-génération : validation des numéros de citation, avertissements nombres/phrases non cités, masquage dès le flux des contacts hors sources / hors `DA_TRUSTED_DOMAINS`, gestion dédiée des blocages pare-feu amont.
- Durcissement production : mode `DA_ENV=production` fail-closed, clés RBAC Bearer, validation SSRF (IP + DNS), en-têtes OWASP, limite de débit IP, sémaphore de concurrence, proxy BFF Next.js, conteneurs Docker durcis et CI épinglée par SHA.
- Banc d'évaluation : jeu de référence, métriques de recherche et de réponse, étude d'ablation.

Hors périmètre actuel :
- Comptes utilisateurs OIDC/SSO et contrôle d'accès par document / multi-tenant RLS.
- Connecteurs SaaS (Google Drive, Notion, SharePoint).
- OCR des PDF scannés.
- Vérification d'ancrage sémantique (NLI) et reranker neuronal.

## Architecture et contraintes

- **Python 3.12** (FastAPI, SQLAlchemy 2, Alembic, uv), **Next.js 16 / React 19 / Tailwind CSS 4**, **PostgreSQL 17 + pgvector**.
- **Couches vérifiées automatiquement par `import-linter`** : `api|cli > services > storage|providers > core` ; `core` reste pur (ni base, ni réseau, ni framework web).
- **Tests déterministes sans GPU ni clé API** (`DA_PROVIDER=fake`) : faux embedder et faux LLM déterministes ; tests DB exécutés contre une vraie instance Postgres de test.
- **Compatibilité drop-in LLM-Shield** : séparation de `DA_OLLAMA_URL` (embeddings) et `DA_LLM_BASE_URL` (chat via `/api/chat` NDJSON ou `/v1/chat/completions` SSE), clé Bearer `DA_LLM_API_KEY`, corrélation `X-Request-ID`.

## Critères de qualité

1. `bash scripts/check.sh` renvoie 0 (ruff, mypy strict, import-linter, pytest avec couverture >= 90 %, eslint, tsc, vitest, next build).
2. Le corpus de démonstration (618 documents, 5 formats) s'ingère en une commande idempotente.
3. Les questions du corpus renvoient une réponse sourcée pointant vers le bon document ; les questions hors corpus sont refusées sans citation inventée.
4. Le banc d'évaluation atteint `hit@5 >= 0,85` et taux de refus correct `>= 0,80` (mesuré : `0,98` et `1,00`).
5. Les images Docker backend et frontend construisent proprement et la CI GitHub Actions est au vert.

## Décisions prises (ADR)

- **Recherche plein texte pondérée par l'IDF** : `ts_rank_cd` ignore la rareté des mots ; pondérer chaque lexème par l'IDF de BM25 a fait passer `hit@5` de `0,87` à `0,98` sans dépendance externe supplémentaire (`pg_search`).
- **Sans LangChain ni LlamaIndex** : chaque étape du RAG (parsing, découpage, fusion, prompt, citations, contrôles de réponse) est écrite explicitement pour rester lisible, testable et auditable.
- **PostgreSQL + pgvector** plutôt qu'une base vectorielle dédiée : une seule base pour les métadonnées et les vecteurs, transactions ACID et jointures SQL.
- **Contrôles de réponse déterministes** : nombres absents des passages cités et phrases sans citation signalés ; contacts hors sources ou hors `DA_TRUSTED_DOMAINS` masqués dès le flux SSE (`stream_cut`).
- **Proxy BFF Next.js (`/api/proxy/*`)** : permet au navigateur d'appeler l'API en même origine sans exposer `DA_API_KEY` ni `DA_ADMIN_API_KEY` dans le bundle client et sans figer l'URL backend au build.
- **Séparation embeddings / génération LLM** : indispensable pour intercaler un pare-feu de chat comme LLM-Shield (`/api/chat` ou `/v1/chat/completions`) sans casser les embeddings locaux Ollama (`/api/embed`).
