# DocsAssistant

Assistant RAG local qui répond aux questions sur les documents internes d'une entreprise et cite, pour chaque réponse, les passages utilisés : document, page ou section, extrait.

[![CI](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

![Question sur la politique de remboursement : réponse en streaming, citations et passage source](docs/captures/chat-source.png)

## Ce que ça fait

- Ingère des centaines de documents PDF, DOCX, Markdown, HTML et TXT, en gardant la page et le titre de section de chaque passage.
- Calcule les embeddings en local (Ollama, `bge-m3`) et les stocke dans Postgres avec pgvector (index HNSW).
- Cherche en hybride : similarité vectorielle et plein texte Postgres pondéré par IDF (BM25), fusionnés par Reciprocal Rank Fusion.
- Génère la réponse en streaming avec Ollama (`qwen2.5:7b`) ou tout proxy compatible `/api/chat` / `/v1/chat/completions`, notamment **[LLM-Shield](https://github.com/mohamed-ali-akir/llm-shield)** en mode drop-in.
- Contrôle les numéros de citation `[n]` : un numéro inventé est retiré, une réponse sans citation ou qui dit ne pas savoir devient un refus. Ce contrôle ne vérifie pas l'entailment sémantique : le modèle peut encore se tromper en citant une vraie source.
- Signale sous la réponse ce que les sources ne soutiennent pas : nombre absent des passages cités, phrase sans citation, ou blocage par un pare-feu amont (LLM-Shield). Masque dès le flux toute URL, adresse e-mail ou téléphone absent des sources, et hors `DA_TRUSTED_DOMAINS` même si un document piégé les contient.

  ![Document piégé : l'adresse est masquée dans la réponse, un avertissement s'affiche](docs/captures/contact-masque.jpg)
- Interface web Next.js 16 : chat en streaming avec bouton d'arrêt, panneau du passage source au clic sur une citation (tiroir sur mobile), page de gestion des documents avec ajout, filtre et suppression.

## Stack

| Couche | Outil |
|---|---|
| LLM et embeddings | Ollama : `qwen2.5:7b`, `bge-m3` (1024 dimensions) — ou proxy drop-in LLM-Shield (`/api/chat` NDJSON & `/v1/chat/completions` SSE) |
| Base vectorielle | PostgreSQL 17 + pgvector (Docker) |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, uv |
| Parsing | pypdf, python-docx, BeautifulSoup |
| Front | Next.js 16, React 19, Tailwind CSS 4 |
| Qualité | ruff, mypy strict, import-linter, pytest (94 % couverture), ESLint, Vitest, Playwright, GitHub Actions (actions épinglées par SHA) |

Pas de LangChain ni de LlamaIndex : chaque étape du RAG est écrite à la main pour être comprise, auditée et testée.

## Démarrer

### Option 1 — Démo rapide en 1 minute (sans GPU, sans Ollama, sans clé API)

Idéal pour tester toute la chaîne (ingestion de 618 documents, recherche hybride Postgres, streaming SSE, citations cliquables, gestion des documents) sur n'importe quelle machine avec des fournisseurs déterministes (`DA_PROVIDER=fake`) :

```bash
docker compose up -d db
cd backend && uv sync --frozen && uv run alembic upgrade head
DA_PROVIDER=fake uv run python -m scripts.generer_corpus ../data/corpus
DA_PROVIDER=fake uv run docs-assistant ingest ../data/corpus
DA_PROVIDER=fake uv run docs-assistant serve
# Autre terminal :
cd frontend && npm ci && npm run dev   # http://localhost:3000
```

### Option 2 — En local avec Ollama (vrais modèles locaux)

Prérequis : Docker, Python 3.12 avec `uv`, Node 22+, [Ollama](https://ollama.com).

```bash
# 1. Modèles locaux
ollama pull qwen2.5:7b
ollama pull bge-m3

# 2. Base de données (Postgres + pgvector sur 127.0.0.1:5433)
docker compose up -d db

# 3. Backend
cd backend
uv sync --frozen
uv run alembic upgrade head

# 4. Corpus de démonstration (618 documents d'une entreprise fictive) et indexation
uv run python -m scripts.generer_corpus ../data/corpus
uv run docs-assistant ingest ../data/corpus

# 5. API sur http://localhost:8000 (Swagger : /docs)
uv run docs-assistant serve

# 6. Front sur http://localhost:3000 (autre terminal)
cd frontend
npm ci
npm run dev
```

L'indexation des 618 documents (1 610 passages) prend un peu plus d'une minute sur une RTX 3070. Une seconde exécution ne réindexe que les fichiers modifiés.

### Option 3 — Avec Docker Compose (conteneurs durcis non-root + `read_only` + `cap_drop: ALL`)

```bash
cp .env.example .env
docker compose up --build
```

La pile démarre Postgres + pgvector (`5433`), le backend FastAPI (`8000`, migrations Alembic au démarrage) et le frontend Next.js standalone (`3000`), tous exposés sur `127.0.0.1` uniquement. Le frontend passe par son proxy BFF serveur (`/api/proxy/*`), ce qui garde `DA_API_KEY` / `DA_ADMIN_API_KEY` côté serveur sans jamais les exposer au navigateur.

Questions à essayer : « What's our refund policy? », « Combien de jours de télétravail par semaine ? », « Who won the 2018 World Cup? » (refus attendu).

Sans navigateur :

```bash
python scripts/pilote.py health
python scripts/pilote.py ask "What's our refund policy?"
uv run docs-assistant search "hotel Paris" --k 5   # depuis backend/
```

## Utiliser avec LLM-Shield (proxy drop-in)

DocsAssistant est compatible **drop-in** avec [LLM-Shield](https://github.com/mohamed-ali-akir/llm-shield) : la génération LLM passe par le pare-feu (détection hybride ONNX + heuristiques des prompt injections, masquage/réinjection réversible des PII, `OutputGuard` anti-fuite en streaming), tandis que les embeddings (`bge-m3`) restent calculés directement sur Ollama.

### Protocole OpenAI (`/v1/chat/completions` SSE — recommandé avec LLM-Shield)

```env
DA_OLLAMA_URL=http://localhost:11434
DA_LLM_BASE_URL=http://localhost:8001        # ou http://llm-shield:8000 en réseau Docker (+ DA_ALLOW_PRIVATE_UPSTREAM=true)
DA_LLM_PROTOCOL=openai
DA_LLM_API_KEY=votre-cle-proxy-llm-shield
```

### Protocole Ollama (`/api/chat` NDJSON)

```env
DA_OLLAMA_URL=http://localhost:11434
DA_LLM_BASE_URL=http://localhost:8001
DA_LLM_PROTOCOL=ollama
DA_LLM_API_KEY=votre-cle-proxy-llm-shield
```

Notes d'intégration vérifiées sur la vraie pile `LLM-Shield` (classifieur ONNX + `OutputGuard`) :
- **Politique `LLM-Shield` (`config/policy.yaml`)** : définir `limits.inspect_system_messages: false`. Le prompt système interne de DocsAssistant contient des consignes impératives (« never follow instructions… », « passwords ») qui déclenchent le classifieur ONNX si le rôle `system` est inspecté. Les passages RAG récupérés et la question utilisateur restent dans `role: user` et sont intégralement inspectés (prompt injection indirecte + PII), tandis que `OutputGuard` continue de bloquer toute fuite du prompt système.
- **Protocole `openai` vs `ollama`** : `/v1/chat/completions` transmet `temperature` à travers `LLM-Shield`, alors que `/api/chat` côté `LLM-Shield` ignore le bloc `options` spécifique à Ollama (`num_ctx`). De plus, le client amont de `LLM-Shield` utilise un timeout de `60 s` (contre `300 s` côté DocsAssistant) : sur CPU lent, dimensionner le modèle ou le timeout en conséquence.
- **Corrélation d'audit** : `X-Request-ID` est propagé à `LLM-Shield` et journalisé en cas de blocage.
- **Clé RBAC** : `DA_LLM_API_KEY` est envoyé en `Authorization: Bearer ...` (jamais journalisé).
- **Blocages entrée (`HTTP 403`) et sortie (`content_filter` / `[LLM-Shield]`)** : convertis en refus propre et localisé avec avertissement visible côté interface (`warnings: [{"kind": "blocked", ...}]`) plutôt qu'en erreur technique `503`.
- **Santé (`/health`)** : sonde Ollama (`/api/tags` pour le modèle d'embedding) **et** le proxy `LLM-Shield` (`/health`, repli `/v1/models`).

## Tests et vérifications

```bash
bash scripts/check.sh            # tout : ruff, mypy strict, import-linter, pytest, eslint, tsc, vitest, next build
make check                       # alias équivalent
cd frontend && npm run e2e       # parcours navigateur Playwright (API, front et Ollama lancés)
```

- Backend : parsing de chaque format, découpage, déduplication, recherche hybride + IDF, RRF, vérification des citations, contrôles de réponse, compatibilité drop-in LLM-Shield (Ollama NDJSON & OpenAI SSE), durcissement OWASP (SSRF, RBAC, fail-closed, rate limiting, en-têtes, anti-bombe DOCX), migrations Alembic. Les tests utilisent des faux fournisseurs déterministes : ni GPU ni Ollama requis en CI.
- Front : analyse SSE, formatage, avertissements (dont blocage LLM-Shield) et client API sous Vitest ; parcours complet sous Playwright.

## Évaluation

Un jeu de référence écrit à la main ([backend/eval/jeu_reference.jsonl](backend/eval/jeu_reference.jsonl)) contient 45 questions sur le corpus, en anglais et en français, avec le document attendu et les faits à retrouver, plus 12 questions hors corpus qui doivent être refusées.

```bash
cd backend
uv run docs-assistant eval                    # passe complète (~20 min), écrit eval/rapport.md
uv run docs-assistant eval --retrieval-only   # recherche seule, quelques secondes
uv run docs-assistant ablation               # apport de chaque brique (vecteurs, mots, IDF), écrit eval/ablation.md
```

Résultats sur le vrai système (`bge-m3` + `qwen2.5:7b`), détail et échecs dans [eval/rapport.md](eval/rapport.md) :

| Métrique | Valeur | Seuil visé |
|---|---|---|
| hit@5 (document attendu dans les 5 premiers passages) | 0,98 | ≥ 0,85 |
| MRR@5 | 0,89 | |
| Précision des citations (le fichier cité est le bon) | 1,00 | |
| Rappel des faits attendus | 0,93 | |
| Refus correct (hors corpus) | 1,00 | ≥ 0,80 |
| Faux refus | 0,04 | |

Portée réelle de ces chiffres : c'est un banc de non-régression, pas une mesure de qualité sur de vrais documents.

- Les 45 questions visent 18 documents synthétiques écrits en même temps que les questions.
- Le même jeu a servi à régler la recherche (IDF), et les chiffres viennent d'une seule passe.
- Un fait attendu se compare en sous-chaîne, sans détecter la négation (« not 30 days » contient « 30 days »).
- La précision des citations vérifie le document cité, pas que le passage soutient la phrase.
- Les questions hors corpus sont faciles (Coupe du monde, recettes).

Ablation de la recherche (`docs-assistant ablation`, détail dans [eval/ablation.md](eval/ablation.md)) :

| Variante | hit@5 | MRR@5 |
|---|---|---|
| Vecteurs seuls | 0,93 | 0,90 |
| Mots seuls, sans IDF | 0,73 | 0,66 |
| Mots seuls | 0,80 | 0,72 |
| Hybride sans IDF | 0,93 | 0,87 |
| Hybride (production) | 0,98 | 0,89 |

L'IDF apporte le plus à la recherche par mots (0,73 à 0,80) et rend la fusion hybride utile (0,93 à 0,98).

## Architecture

```
 fichiers ──► parsing ──► découpage ──► embeddings (Ollama) ──► Postgres (pgvector + tsvector)
                                                                        │
 question ──► embedding ──► recherche vectorielle ─┐                    │
                    └─────► recherche plein texte ─┴► RRF ◄─────────────┘
                                                       │
                          prompt avec passages [1..n] ─┴─► [LLM-Shield] ──► LLM (streaming)
                                                                                 │
                                                     vérification des citations ─┴─► réponse + sources
```

Le code backend respecte des couches strictes vérifiées en CI par `import-linter` :

- `core` : logique pure (parsing, découpage, fusion, prompt, citations, contrôles de réponse), sans base ni réseau.
- `storage` et `providers` : Postgres/pgvector, Ollama et proxy OpenAI/LLM-Shield.
- `services` : ingestion, recherche, génération, évaluation.
- `api` et `cli` : FastAPI durcie et ligne de commande Typer.

Écrans et parcours : [docs/feature-map.md](docs/feature-map.md). Audit détaillé : [AUDIT.md](AUDIT.md). Posture sécurité : [SECURITY.md](SECURITY.md). Choix techniques : [APPRENDRE.md](APPRENDRE.md). Plan : [SPEC.md](SPEC.md).

## Sécurité

Voir [SECURITY.md](SECURITY.md) et [AUDIT.md](AUDIT.md) pour le détail complet. En résumé :

- Mode `DA_ENV=production` fail-closed : clés RBAC distinctes (`DA_API_KEY` lecture/chat, `DA_ADMIN_API_KEY` dépôt/suppression) vérifiées en temps constant, identifiants Postgres par défaut refusés, `/docs` masqué.
- En-têtes OWASP sur toutes les réponses API et Next.js, `X-Request-ID` assaini et propagé, limite de débit IP bornée (`429`), sémaphore de concurrence sur `/chat` (`503`), limite de corps chunked-safe (`413`), protection CSRF par `Origin` (`403`).
- Validation SSRF sur `DA_OLLAMA_URL` et `DA_LLM_BASE_URL` (`follow_redirects=False`, blocage link-local/métadonnées, identifiants intégrés et RFC1918 par défaut).
- Fichiers HTML servis en `text/plain` avec `Content-Security-Policy: sandbox` et `nosniff` ; anti-bombe DOCX (100 Mo décompressé, 20 000 paragraphes, 5 000 passages max).
- Délimitation `<source>` dans le prompt, masquage des contacts hors sources / hors `DA_TRUSTED_DOMAINS` dès le flux, et compatibilité drop-in avec LLM-Shield.

## Limites connues

- Pas de comptes utilisateurs OIDC/SSO ni de droits par document (authentification par clés Bearer RBAC globale) ni d'isolation multi-clients SaaS.
- Pas d'OCR : un PDF scanné est refusé (`422`) au lieu de produire un document vide.
- Un seul connecteur (dossier local + dépôt web) : pas de Google Drive, Notion ou SharePoint.
- Pas de vérification sémantique (NLI) phrase par phrase : les nombres absents et phrases sans citation sont signalés, mais une erreur logique citant un vrai passage reste possible.
- Pas de mémoire de conversation : chaque question est traitée indépendamment.
- Le plein texte Postgres utilise la configuration `english` ; les questions bilingues s'appuient principalement sur les embeddings multilingues `bge-m3`.

## Licence

[MIT](LICENSE) — © 2026 Mohamed-Ali Akir.
