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

## J2 — Corpus et ingestion des documents

### Choix techniques

- **Un parseur par format, une sortie commune** (`core/parsing.py`) : chaque fichier devient une liste de blocs `(texte, page, section)`. La suite du pipeline ne connaît plus le format. Garder la page et la section dès la lecture, c'est ce qui permet plus tard de citer « Refund Policy, page 2, section 3 ». Alternative écartée : `unstructured` ou `docling`. Ils sont plus complets (OCR, tableaux PDF), mais lourds et opaques pour apprendre.
- **Découpage par structure, puis par taille** (`core/chunking.py`) : un passage ne traverse jamais une page ni une section, fait au plus 1000 caractères et reprend les dernières phrases du précédent (chevauchement de 150). Un découpage fixe tous les N caractères (le `CharacterTextSplitter` de LangChain) coupe au milieu des phrases et mélange deux sections : la citation devient fausse. Le texte donné à l'embedding commence par « Titre > Section » (*contextual chunk header*) : un passage « Lunch is reimbursed up to EUR 25 » est bien plus facile à retrouver s'il sait qu'il vient de la *Travel and Expense Policy*.
- **Empreinte SHA-256 par fichier** : réingérer 600 documents inchangés ne coûte rien (« unchanged 618 »). Un fichier modifié voit ses passages remplacés, une copie identique est ignorée. En production, c'est ce qui évite de recalculer des milliers d'embeddings (et de payer l'API) à chaque synchronisation.

La relecture a trouvé 9 défauts de parsing (texte de `<div>` HTML perdu, tableaux Word ignorés, élément de liste PDF pris pour un titre…). Chacun a maintenant un test dans `backend/tests/test_parsing.py`. Le parsing est la partie la plus sous-estimée d'un RAG : une information perdue à la lecture ne sera jamais retrouvée, quel que soit le modèle.

### À toi de coder

Ajoute une option `--prune` à `docs-assistant ingest` : elle supprime de la base les documents de ce dossier dont le fichier n'existe plus. Test à écrire dans `backend/tests/test_ingestion.py` : ingérer deux fichiers, en supprimer un, réingérer avec `prune=True`, vérifier qu'il reste un document et que ses passages ont disparu (la cascade SQL le fait).

### Questions d'entretien

1. Comment choisis-tu la taille des chunks et le chevauchement ? Que se passe-t-il si les chunks sont trop petits, ou trop grands ?
2. Ton système doit réindexer 50 000 documents chaque nuit. Comment évites-tu de tout recalculer ?
