# DocsAssistant

Assistant qui répond aux questions sur les documents internes d'une entreprise et montre exactement d'où vient chaque information : document, page ou section, passage.

[![CI](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml)

![Question sur la politique de remboursement : réponse en streaming, citations et passage source](docs/captures/chat-source.png)

## Ce que ça fait

- Ingère des centaines de documents PDF, DOCX, Markdown, HTML et TXT, en gardant la page et le titre de section de chaque passage.
- Calcule les embeddings en local (Ollama, `bge-m3`) et les stocke dans Postgres avec pgvector (index HNSW).
- Cherche en hybride : similarité vectorielle et plein texte Postgres, fusionnés par Reciprocal Rank Fusion.
- Génère la réponse avec un LLM local (`qwen2.5:7b`), en streaming, à partir des seuls passages retrouvés.
- Vérifie les citations `[n]` : une citation qui ne correspond à aucun passage est retirée, une réponse sans source devient un refus.
- Refuse de répondre quand les documents ne contiennent pas l'information, au lieu d'inventer.
- Interface web : chat, panneau du passage source au clic sur une citation, page de gestion des documents avec ajout de fichier.

## Stack

| Couche | Outil |
|---|---|
| LLM et embeddings | Ollama 0.40 : `qwen2.5:7b`, `bge-m3` (1024 dimensions) |
| Base vectorielle | PostgreSQL 17 + pgvector 1.0 (Docker) |
| Backend | Python 3.12, FastAPI 0.166, SQLAlchemy 2.1, Alembic, uv |
| Parsing | pypdf, python-docx, BeautifulSoup |
| Front | Next.js 16, React 19, Tailwind CSS 4 |
| Qualité | ruff, mypy strict, import-linter, pytest, Vitest, Playwright, GitHub Actions |

Pas de LangChain ni de LlamaIndex : chaque étape du RAG est écrite à la main pour être comprise et testée.

## Démarrer

Prérequis : Docker, Python 3.12 avec `uv`, Node 22 ou plus, [Ollama](https://ollama.com).

```bash
# 1. Modèles locaux
ollama pull qwen2.5:7b
ollama pull bge-m3

# 2. Base de données (Postgres + pgvector sur le port 5433)
docker compose up -d db

# 3. Backend
cd backend
uv sync
uv run alembic upgrade head

# 4. Corpus de démonstration (618 documents d'une entreprise fictive) et indexation
uv run python -m scripts.generer_corpus ../data/corpus
uv run docs-assistant ingest ../data/corpus

# 5. API sur http://localhost:8000 (Swagger : /docs)
uv run docs-assistant serve

# 6. Front sur http://localhost:3000 (autre terminal)
cd frontend
npm install
npm run dev
```

L'indexation des 618 documents (1 610 passages) prend un peu plus d'une minute sur une RTX 3070. Une seconde exécution ne réindexe que les fichiers modifiés.

Questions à essayer : « What's our refund policy? », « Combien de jours de télétravail par semaine ? », « Who won the 2018 World Cup? » (refus attendu).

Sans navigateur :

```bash
python scripts/pilote.py ask "What's our refund policy?"
uv run docs-assistant search "hotel Paris" --k 5   # depuis backend/
```

## Tests

```bash
bash scripts/check.sh            # tout : lint, types, couches, tests backend, tests et build du front
cd frontend && npm run e2e       # parcours navigateur (API, front et Ollama lancés)
```

- Backend : parsing de chaque format, découpage, déduplication, recherche, fusion RRF, vérification des citations, streaming et refus, API (upload, sécurité des fichiers). Les tests utilisent un faux embedder et un faux LLM déterministes : ni GPU ni Ollama en CI. Ceux qui touchent Postgres tournent contre une vraie base de test.
- Front : analyse du flux SSE (Vitest) ; parcours complet sous Playwright (réponse sourcée, clic sur une citation, refus, page documents).
- Un test vérifie que les modèles SQLAlchemy et les migrations Alembic décrivent le même schéma.

## Évaluation

Un jeu de référence écrit à la main ([backend/eval/jeu_reference.jsonl](backend/eval/jeu_reference.jsonl)) contient 45 questions sur le corpus, en anglais et en français, avec le document attendu et les faits à retrouver, plus 12 questions hors corpus qui doivent être refusées.

```bash
cd backend
uv run docs-assistant eval                    # passe complète (~20 min), écrit eval/rapport.md
uv run docs-assistant eval --retrieval-only   # recherche seule, quelques secondes
```

Résultats sur le vrai système (`bge-m3` + `qwen2.5:7b`), détail et échecs dans [eval/rapport.md](eval/rapport.md) :

| Métrique | Valeur | Seuil visé |
|---|---|---|
| hit@5 (document attendu dans les 5 premiers passages) | 0,98 | ≥ 0,85 |
| MRR@5 | 0,89 | |
| Précision des citations | 1,00 | |
| Rappel des faits attendus | 0,93 | |
| Refus correct (hors corpus) | 1,00 | ≥ 0,80 |
| Faux refus | 0,04 | |

Le banc a révélé un défaut : le classement plein texte de Postgres (`ts_rank_cd`) ignore la rareté des mots. Je l'ai pondéré par l'IDF de BM25, et hit@5 est passé de 0,87 à 0,98. Ces chiffres viennent d'une seule passe et du même jeu qui a servi à mesurer ce correctif : ils sont un peu optimistes.

## Architecture

```
 fichiers ──► parsing ──► découpage ──► embeddings ──► Postgres (pgvector + tsvector)
                                                              │
 question ──► embedding ──► recherche vectorielle ─┐          │
                    └─────► recherche plein texte ─┴► RRF ◄───┘
                                                       │
                              prompt avec passages [1..n] ──► LLM (streaming)
                                                       │
                              vérification des citations ──► réponse + sources
```

Le code backend est découpé en couches, et import-linter fait échouer la CI si une couche importe au-dessus d'elle :

- `core` : logique pure (parsing, découpage, fusion, prompt, citations), sans base ni réseau.
- `storage` et `providers` : Postgres et Ollama.
- `services` : ingestion, recherche, génération.
- `api` et `cli` : FastAPI et la ligne de commande.

Écrans et parcours : [docs/feature-map.md](docs/feature-map.md). Choix techniques et exercices par étape : [APPRENDRE.md](APPRENDRE.md). Plan et décisions : [SPEC.md](SPEC.md).

## Sécurité

- Les fichiers HTML déposés sont servis en `text/plain` avec `Content-Security-Policy: sandbox` et `nosniff` : pas de script exécuté depuis un document.
- Nom de fichier assaini à l'upload, taille maximale (25 Mo), extensions autorisées seulement.
- Les réponses de l'API n'exposent jamais le chemin du fichier sur le serveur.
- Les caractères `%` et `_` du filtre de recherche sont échappés.

## Limites connues

- Pas d'authentification ni de droits par document : tout utilisateur voit tout le corpus.
- Pas d'OCR : un PDF scanné ne donne aucun texte.
- Un seul connecteur, le dossier local (pas de Google Drive, Notion ou SharePoint).
- Le corpus de démonstration est synthétique ; les résultats sur de vrais documents d'entreprise restent à mesurer.
- Un document supprimé du dossier n'est pas retiré de l'index.
- Une réponse qui cite des sources tout en disant ne pas savoir passe la vérification des citations.
- Une question en français sur un document en anglais ne s'appuie que sur la recherche vectorielle ; un reranker améliorerait les cas limites.
