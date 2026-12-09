# Apprendre avec DocsAssistant

Une section par jalon : les choix importants, une petite tâche à coder toi-même (avec le test qui la valide), et deux questions d'entretien.

## J1 — Socle et outillage

### Choix techniques

- **Postgres + pgvector dans Docker** plutôt que Pinecone, Qdrant ou Chroma. Une seule base garde les métadonnées (titre, page, date) et les vecteurs, avec des transactions et des jointures SQL. On peut filtrer (« seulement les documents RH ») et chercher par similarité dans la même requête. Les bases dédiées gagnent au-delà de dizaines de millions de vecteurs, ce qui n'est pas le cas ici.
- **Architecture en couches vérifiée par un outil** (import-linter, dans `backend/pyproject.toml`) : `api|cli > services > storage|providers > core`. `core` ne connaît ni la base ni le réseau, donc découpage, fusion des résultats et analyse des citations se testent en millisecondes. L'alternative « tout dans les routes FastAPI » marche pour une démo et devient intestable dès qu'on change de LLM.
- **Fournisseurs interchangeables** (`DA_PROVIDER=ollama|fake`) : en test et en CI, un faux embedder et un faux LLM déterministes remplacent Ollama. La CI n'a pas de GPU, et un test qui dépend d'un LLM n'est jamais deux fois identique.

### À toi de coder

Ajoute à `/health` un champ `documents` : le nombre de documents indexés (0 tant que J2 n'est pas fait, puisque la table n'existe pas). Le test : dans `backend/tests/test_health.py`, vérifie que `body["documents"]` est un entier ≥ 0. Lance `bash scripts/check.sh backend`.

### Questions d'entretien

1. Pourquoi stocker les vecteurs dans Postgres plutôt que dans une base vectorielle dédiée ? Dans quel cas changerais-tu d'avis ?
2. Comment testes-tu un système qui appelle un LLM, alors que ses réponses ne sont pas déterministes ?
