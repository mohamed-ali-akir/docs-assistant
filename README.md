# DocsAssistant

Assistant qui répond aux questions sur les documents internes d'une entreprise et cite, pour chaque réponse, les passages utilisés : document, page ou section, extrait.

Projet d'apprentissage, pas un produit prêt à vendre : voir [AUDIT.md](AUDIT.md) pour ce qui manque.

[![CI](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamed-ali-akir/docs-assistant/actions/workflows/ci.yml)

![Question sur la politique de remboursement : réponse en streaming, citations et passage source](docs/captures/chat-source.png)

## Ce que ça fait

- Ingère des centaines de documents PDF, DOCX, Markdown, HTML et TXT, en gardant la page et le titre de section de chaque passage.
- Calcule les embeddings en local (Ollama, `bge-m3`) et les stocke dans Postgres avec pgvector (index HNSW).
- Cherche en hybride : similarité vectorielle et plein texte Postgres, fusionnés par Reciprocal Rank Fusion.
- Génère la réponse avec un LLM local (`qwen2.5:7b`), en streaming, en lui donnant les passages retrouvés comme seules sources autorisées.
- Contrôle les numéros de citation `[n]` : un numéro qui ne correspond à aucun passage est retiré, une réponse sans citation ou qui dit ne pas savoir devient un refus. Ce contrôle ne vérifie pas que le passage cité soutient la phrase : le modèle peut encore se tromper en citant une vraie source.
- Signale sous la réponse ce que les sources ne soutiennent pas : un nombre absent des passages que la phrase cite (« 1 080 € par an » quand la source dit 30 € par mois), une phrase sans citation. Masque une URL, une adresse e-mail ou un téléphone absent des sources, dès le flux ; avec `DA_TRUSTED_DOMAINS='["acme.com"]'`, masque aussi ceux d'un autre domaine, même si un document piégé les contient.

  ![Document piégé : l'adresse est masquée dans la réponse, un avertissement s'affiche](docs/captures/contact-masque.jpg)
- Refuse quand aucun passage ne permet de répondre. Il refuse aussi parfois à tort, quand la recherche rate le bon passage.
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

Le banc a révélé un défaut : le classement plein texte de Postgres (`ts_rank_cd`) ignore la rareté des mots. Je l'ai pondéré par l'IDF de BM25, et hit@5 est passé de 0,87 à 0,98. 

Portée réelle de ces chiffres : c'est un banc de non-régression, pas une mesure de qualité sur de vrais documents.

- Les 45 questions visent 18 documents synthétiques que j'ai écrits en même temps que les questions.
- Le même jeu a servi à régler la recherche, et les chiffres viennent d'une seule passe.
- Un fait attendu se compare en sous-chaîne, sans détecter la négation : « not 30 days » contient « 30 days ».
- La précision des citations ne regarde que le fichier cité, pas si le passage soutient la phrase.
- Les questions hors corpus sont faciles (Coupe du monde, recettes).

Ablation de la recherche (`docs-assistant ablation`, même jeu : hit@5 et MRR sur ses 45 questions du corpus, sans LLM, détail dans [eval/ablation.md](eval/ablation.md)) :

| Variante | hit@5 | MRR@5 |
|---|---|---|
| Vecteurs seuls | 0,93 | 0,90 |
| Mots seuls, sans IDF | 0,73 | 0,66 |
| Mots seuls | 0,80 | 0,72 |
| Hybride sans IDF | 0,93 | 0,87 |
| Hybride (production) | 0,98 | 0,89 |

L'IDF apporte le plus à la recherche par mots (0,73 à 0,80) et c'est lui qui rend la fusion utile (0,93 à 0,98). L'hybride trouve plus souvent le bon document dans les 5 premiers, mais le classe un peu moins haut que les vecteurs seuls (MRR 0,89 contre 0,90) : sur ce corpus, le gain vient des questions que les vecteurs ratent, pas du rang.

Des questions posées en dehors du jeu ont produit des réponses fausses avec une citation : voir [AUDIT.md](AUDIT.md).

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
- Le corps d'une requête est coupé au-delà de 26 Mo, même envoyé sans taille annoncée ; un DOCX qui se décompresserait au-delà de 100 Mo est refusé, comme un document de plus de 5 000 passages.
- Une page web d'un autre site ne peut pas déposer de document : les écritures dont l'en-tête `Origin` n'est pas autorisé sont refusées (`DA_CORS_ORIGINS`).
- Les passages sont donnés au modèle entre balises, avec la consigne de ne jamais suivre une instruction écrite dans un document. Cela réduit l'injection de prompt par un document piégé sans l'empêcher : tant qu'il n'y a pas de comptes, n'importe qui peut déposer un document.

L'API n'a ni comptes ni droits : elle ne doit être exposée qu'à des utilisateurs de confiance. Détails dans [AUDIT.md](AUDIT.md).

## Limites connues

- Pas d'authentification ni de droits par document : tout utilisateur voit tout le corpus.
- Pas d'OCR : un PDF scanné ne donne aucun texte.
- Un seul connecteur, le dossier local (pas de Google Drive, Notion ou SharePoint).
- Le corpus de démonstration est synthétique ; les résultats sur de vrais documents d'entreprise restent à mesurer.
- Un document supprimé du dossier n'est pas retiré de l'index automatiquement (`docs-assistant delete <id>` l'efface à la main).
- Le modèle peut se tromper en citant une vraie source (calcul faux, condition mal lue) : rien ne vérifie que le passage cité soutient la phrase.
- Pas de conversation : chaque question est traitée seule, une question de suivi (« et par mois ? ») perd le sujet.
- Documents contradictoires ou versions successives : l'assistant en choisit un sans le signaler.
- Une question en français sur un document en anglais ne s'appuie que sur la recherche vectorielle ; un reranker améliorerait les cas limites.
- PDF : en-têtes et pieds de page répétés, colonnes et tableaux sont mal extraits.

La liste complète, avec les correctifs proposés, est dans [AUDIT.md](AUDIT.md).
