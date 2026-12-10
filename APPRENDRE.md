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

## J3 — Embeddings et recherche hybride

### Choix techniques

- **Embeddings bge-m3 via Ollama** (1024 dimensions, multilingue) : la question en français « Combien de jours de télétravail ? » retrouve la *Politique de télétravail*, et une question en anglais trouve un document anglais. Les vecteurs sont normalisés (longueur 1), donc distance cosinus et produit scalaire classent pareil. Alternatives : `text-embedding-3-small` d'OpenAI (payant, données envoyées) ou `sentence-transformers` en Python (il faudrait PyTorch dans l'API). Changer de modèle oblige à tout réindexer : des vecteurs de deux modèles différents ne se comparent pas.
- **Index HNSW** (`ix_chunks_embedding`) : un graphe où chaque vecteur est relié à ses voisins proches, parcouru du général au précis. La recherche est approchée (elle peut rater un voisin) mais reste rapide sur des millions de vecteurs. IVFFlat, l'autre index de pgvector, demande des données déjà présentes pour construire ses groupes et se dégrade quand on ajoute des documents.
- **Recherche hybride + RRF** (`services/retrieval.py`, `core/fusion.py`) : on lance deux recherches (vecteurs et mots) et on additionne `1/(60 + rang)`. On le voit sur le vrai corpus : pour « What's our refund policy? », le meilleur passage est 2e en vecteurs et 1er en mots ; la fusion le met en tête. Pour « IR-7 », seuls les mots trouvent la procédure de façon sûre : un embedding ne « comprend » pas un code arbitraire.

Un bug réel trouvé par un test : `to_tsquery` racinisait une seconde fois des mots déjà racinisés (« expenses » → « expens » → « expen »), et le titre ne matchait plus. Le test `test_words_of_the_document_title_are_searchable` l'empêche de revenir.

### À toi de coder

Ajoute un filtre `fmt` à `search()` (par exemple, seulement les PDF) : une jointure sur `documents` dans les deux requêtes de `storage/search.py`. Test dans `backend/tests/test_retrieval.py` : avec `fmt="md"`, aucun résultat n'est un PDF. Question bonus : pourquoi filtrer *dans* la requête SQL plutôt qu'après la fusion ? (Indice : `candidates=30`.)

### Questions d'entretien

1. Qu'est-ce qu'un embedding, et pourquoi deux phrases de sens proche ont-elles des vecteurs proches ?
2. Pourquoi la recherche vectorielle seule ne suffit-elle pas en entreprise ? Comment combines-tu deux classements dont les scores n'ont pas la même échelle ?

## J4 — Génération RAG avec citations et API

### Choix techniques

- **Des sources numérotées dans le prompt, des citations vérifiées dans le code** (`core/prompt.py`, `core/citations.py`). Le modèle reçoit chaque passage entre `<source n=1>` et `</source>` (titre, page, section, texte), et doit finir chaque phrase par `[n]`. Dans le texte des documents, les balises et tout ce qui ressemble à une citation (`[2]`, `[Source 2]`, `(source 4)`) sont neutralisés, pour qu'un document ne puisse pas imiter une autre source. Ensuite, le code ne lui fait pas confiance. Un numéro inexistant est retiré. Les variantes (`[1-3]`, `[Source 2]`) sont normalisées. Une réponse qui ne cite *aucune* source valide est traitée comme un refus. Chaque citation pointe donc vers un passage réellement fourni, avec sa page et sa section. Attention : ce contrôle ne prouve pas que le passage soutient la phrase. L'audit a trouvé des réponses fausses qui citaient une vraie source ; vérifier l'ancrage (NLI, ou un second appel « juge ») est l'étape suivante.
- **Le refus est un mot-clé, pas une phrase** (`NOT_FOUND`). Le modèle n'a pas à traduire « je ne sais pas ». Le code reconnaît le mot-clé et affiche une phrase dans la langue de la question. En streaming, les derniers caractères sont retenus un instant (`_HOLDBACK` dans `services/answering.py`) : ainsi `NOT_FOUND` n'apparaît jamais à l'écran, même s'il arrive en plusieurs morceaux ou en `**gras**`.
- **Streaming SSE** (`POST /chat`) : la réponse s'affiche mot à mot, comme ChatGPT. L'événement final `done` fait foi : il contient le texte vérifié et les citations, et le front remplace le texte reçu en flux. La recherche se fait *avant* le flux, pour libérer la connexion à la base pendant que le modèle écrit (plusieurs secondes).
- **Sécurité de l'upload** : nom de fichier nettoyé (pas de `../`), taille limitée, fichier rangé sous son empreinte. Un document HTML envoyé est servi en texte brut avec `Content-Security-Policy: sandbox`, sinon un `<script>` caché dans un document s'exécuterait sur le domaine de l'API (XSS stockée). Les citations ne renvoient que le nom du fichier, jamais le chemin du serveur.

La relecture a trouvé 13 problèmes, dont 3 graves : `NOT_FOUND [1][2]` affiché à l'utilisateur comme réponse, une XSS stockée et des jokers `%`/`_` non échappés dans la recherche de documents. Chacun a son test.

### À toi de coder

Ajoute un historique de conversation : `POST /chat` accepte `history: [{question, answer}]` (3 derniers échanges maximum). `build_messages` les insère comme messages `user`/`assistant` avant la question. Test dans `backend/tests/test_citations.py` : avec un historique de 2 échanges, `build_messages` renvoie 6 messages dans le bon ordre. Réfléchis à ceci : la *recherche* doit-elle utiliser la question seule (« et pour les PDF ? ») ou une question reformulée avec l'historique ?

### Questions d'entretien

1. Comment empêches-tu un LLM d'inventer une réponse dans un système RAG ? Et comment le vérifies-tu, au lieu de l'espérer ?
2. Ton assistant affiche des documents envoyés par les utilisateurs : quels risques de sécurité vois-tu (injection de prompt dans un document, XSS, fuite d'un document vers quelqu'un qui n'y a pas droit) ?

## J5 — Interface Next.js

### Choix techniques

- **Streaming lu à la main** (`frontend/src/lib/sse.ts`) plutôt qu'`EventSource`. `EventSource` ne sait faire que des `GET`, alors que la question part en `POST`. On lit donc le corps de `fetch` morceau par morceau. Un morceau réseau peut couper un événement en deux : le parseur garde un tampon, et un test (`sse.test.ts`) vérifie ce cas.
- **Le texte final remplace le texte en flux** : pendant l'écriture, on montre les mots bruts. À l'événement `done`, on affiche la réponse vérifiée par le backend, où chaque `[n]` devient un bouton. C'est le serveur qui décide de ce qui est une citation valide, jamais l'interface.
- **Tests à deux niveaux** : Vitest pour la logique pure (parseur, découpage des citations), dans `bash scripts/check.sh`. Playwright pour les parcours réels (vraie API, vrai modèle, vrai navigateur), lancé à part avec `npm run e2e` parce qu'il a besoin d'Ollama. Un test e2e a trouvé un bug que ni le typage ni le lint ne voyaient : dans les navigateurs récents, `scrollIntoView` renvoie une Promise, et React refuse un effet qui renvoie autre chose qu'une fonction.

### À toi de coder

Ajoute un bouton « Copier la réponse » sous chaque réponse : il copie le texte et la liste des sources, au format `[1] Titre, page 2, section`. Écris la fonction de formatage dans `src/lib/` et teste-la avec Vitest (une réponse avec deux citations donne trois lignes attendues). Le bouton appelle `navigator.clipboard.writeText`.

### Questions d'entretien

1. Comment afficherais-tu une réponse de LLM en streaming dans une interface web ? Quelles différences entre SSE, WebSocket et polling ?
2. Comment tester de bout en bout une application qui dépend d'un LLM non déterministe ? (Indice : on teste des propriétés, comme « au moins une citation qui pointe vers le bon document », pas le texte exact.)

## J6 — Banc d'évaluation

### Choix techniques

- **Un jeu de référence écrit à la main, versionné** (`backend/eval/jeu_reference.jsonl`) : 45 questions formulées comme un salarié (« Can a customer still get their money back three weeks after the parcel arrived? », pas « refund window »), avec le fichier attendu et des faits courts à retrouver (`["30 days", "30 jours"]`), plus 12 questions hors corpus qui doivent être refusées. Le corpus est fictif et généré : on connaît la bonne réponse, ce qui rend la mesure possible. Alternatives écartées : générer les questions par LLM (rapide, mais elles recopient les phrases du document et gonflent les scores) ou un juge LLM (RAGAS, « LLM-as-a-judge » : utile pour la fidélité, mais lent, non déterministe, et un 7B local juge mal). Les faits attendus se comparent en code (`core/evaluation.py`) : casse, `€`/`eur`, virgule décimale, et un nombre n'est jamais trouvé dans un autre (« 10 » n'est pas dans « 2010 »).
- **Mesurer la recherche et la réponse séparément.** hit@k et MRR disent si le bon document arrive dans le contexte ; la précision des citations, le rappel des faits et les taux de refus disent ce que le LLM en fait. Sans cette séparation, on ne sait pas qui corriger : sur la première passe, 5 des 8 échecs venaient de la recherche, pas du modèle. `--retrieval-only` mesure la recherche en quelques secondes, sans GPU ; la passe complète prend une vingtaine de minutes. Une métrique sans question concernée vaut « n/a », jamais 0.
- **Le banc a trouvé un vrai défaut : `ts_rank_cd` n'a pas d'IDF** (`core/lexical.py`, `storage/search.py`). Avec des mots combinés en OU, un passage qui répète « customer » trois fois passait devant celui qui contient « voucher », le seul mot qui porte la question ; RRF reléguait alors le premier résultat vectoriel. Pondérer chaque mot par l'IDF de BM25 a fait passer hit@5 de 0,87 à 0,98. Alternative : l'extension `pg_search`/ParadeDB (vrai BM25 dans Postgres), plus complète mais une dépendance de plus. Limite restante : un passage 1er en vecteurs mais absent de la liste plein texte reste battu par deux rangs moyens ; un reranker réglerait ça.

### À toi de coder

Ajoute `--repeat N` à `docs-assistant eval` : la passe est lancée N fois et le rapport affiche, pour chaque métrique, la moyenne et l'écart min-max. Écris `aggregate(metrics: list[Metrics]) -> dict[str, tuple[float, float, float]]` dans `core/evaluation.py`. Test dans `backend/tests/test_evaluation.py` : deux `Metrics` avec hit@k 0,8 et 1,0 donnent `(0.9, 0.8, 1.0)`, et une métrique `None` dans toutes les passes reste absente. Question : pourquoi la recherche n'a-t-elle pas besoin de répétitions, alors que la réponse en a besoin ?

### Questions d'entretien

1. Comment évalues-tu un système RAG ? Quelles métriques pour la recherche, lesquelles pour la génération, et pourquoi les séparer ?
2. Ton hit@5 passe de 0,87 à 0,98 après une modification. Qu'est-ce qui pourrait rendre ce chiffre trompeur (jeu trop petit, réglage sur le jeu de test, questions qui recopient les documents), et comment t'en protèges-tu ?

## Audit — Est-ce vendable ?

### Ce que l'audit apprend

- **Un prototype qui marche n'est pas un produit.** Le RAG répondait juste sur les questions du banc, mais il manquait tout ce qu'un acheteur vérifie d'abord : comptes et droits, déploiement, file d'attente devant le GPU, sauvegardes, supervision. La liste complète est dans `AUDIT.md`.
- **Tester ses propres affirmations.** « Vérifie les citations » était vrai à la lettre (les numéros existent) et faux sur le fond (le passage ne soutient pas forcément la phrase). Un auditeur pose des questions hors du banc, et c'est là que sont apparues des réponses fausses avec une vraie source. Moralité : décrire ce que le code contrôle réellement, et mesurer la fidélité (*faithfulness*) en plus de la recherche.
- **Les attaques propres au RAG.** Un document est une entrée non fiable : s'il contient « ignore all previous rules… », le modèle peut obéir (injection de prompt indirecte). Les parades : délimiter les sources et le dire au modèle (fait), réserver le dépôt à des comptes de confiance, vérifier l'ancrage de la réponse. Côté fichiers, un DOCX est un zip : sans contrôle de la taille décompressée, 484 Ko suffisaient à consommer 10 Go de RAM.

### À toi de coder

Le contrôle des nombres est fait (`core/answer_checks.py`, voir la section suivante). Lis `unsupported_numbers` et ses tests, puis trouve une réponse fausse qu'il laisse passer et ajoute-la comme test qui échoue (indice : une réponse qui garde le bon nombre mais change l'unité, « 30 days » au lieu de « 30 euros »).

### Questions d'entretien

1. Ton assistant cite ses sources. Comment prouves-tu qu'une réponse est fidèle au passage cité, et pas seulement qu'elle cite un passage existant ?
2. Quelles attaques sont propres à une application RAG qui indexe des documents envoyés par les utilisateurs, et comment les limites-tu ?

## v3 — Contrôles de la réponse et ablation

### Choix techniques

- **Avertir plutôt que refuser, sauf pour les contacts** (`core/answer_checks.py`). Un nombre absent des passages cités peut être une erreur (« 1 080 € par an » quand la source dit 30 € par mois) ou un calcul juste (« 30 × 12 = 360 »). Refuser aurait supprimé de bonnes réponses ; un avertissement laisse juger. Un faux contact, lui, est le moyen d'une arnaque : il est masqué. Alternative écartée : un second appel au LLM pour juger chaque phrase, plus juste mais deux fois plus lent sur ce GPU.
- **Masquer pendant le flux, pas seulement à la fin.** Le texte part vers l'écran au fil de l'eau : un masquage final arriverait trop tard. `stream_cut` ne coupe qu'entre deux mots et jamais dans une suite de chiffres, si bien qu'une adresse part entière, donc reconnaissable et masquée. Un test vérifie, pour chaque position de coupure, que le début envoyé est bien le début du texte final.
- **Ce que le masquage n'arrête pas.** Dans l'injection de l'audit, l'adresse piégée est dans le document lui-même : « absente des sources » ne la bloque pas. D'où `DA_TRUSTED_DOMAINS`, une liste de domaines admis. C'est une défense par liste blanche, simple et vérifiable, au lieu d'essayer de deviner ce qui est malveillant.
- **Ablation** (`docs-assistant ablation`). Même banc, cinq variantes de la recherche : vecteurs seuls, mots seuls avec et sans IDF, hybride avec et sans IDF. C'est la façon honnête de dire ce que chaque brique apporte, au lieu de l'affirmer.

### À toi de coder

`unsupported_numbers` compare des chiffres sans leur unité. Ajoute une variante qui compare le couple nombre + unité (« 30 days », « 30 euros ») quand l'unité suit le nombre, avec un test : « Refunds within 30 euros [1] » et le passage « within 30 days » doivent donner un avertissement. Puis lance `docs-assistant ablation` et explique en deux phrases pourquoi « Mots seuls, sans IDF » est la variante la plus faible sur ce corpus.

### Questions d'entretien

1. Pourquoi masquer un contact pendant le flux pose-t-il un problème de découpage, et comment t'assures-tu que l'écran ne montre jamais ce que la réponse finale cache ?
2. Qu'est-ce qu'une ablation, et que t'apprend-elle que le score final seul ne dit pas ?
