# DocsAssistant

## Objectif

Un assistant qui répond aux questions sur les documents internes d'une entreprise (des centaines à des milliers de fichiers), avec une réponse générée **uniquement** à partir des documents et des citations qui montrent exactement d'où vient chaque information (document, page ou section, passage).

Projet d'apprentissage et de portfolio : il doit enseigner le traitement de documents, les embeddings, les bases vectorielles et le RAG, avec la stack la plus demandée pour un poste d'AI engineer.

## Utilisateurs et cas d'usage

- Un salarié pose une question en langage naturel (« What's our refund policy? », « Combien de jours de télétravail ? ») et obtient une réponse courte avec des citations cliquables `[1]`, `[2]`.
- Un clic sur une citation ouvre le passage source : nom du document, page ou section, extrait.
- Si les documents ne contiennent pas la réponse, l'assistant le dit au lieu d'inventer.
- Un administrateur ajoute des documents (upload ou dossier) et voit leur état d'indexation.
- Le développeur mesure la qualité du système avec un banc d'évaluation reproductible.

## Périmètre

Inclus :
- Ingestion PDF, DOCX, Markdown, HTML et TXT ; découpage en passages avec métadonnées (page, titre de section).
- Déduplication par empreinte de contenu ; réindexation d'un document modifié.
- Embeddings et stockage dans Postgres + pgvector (index HNSW).
- Recherche hybride : vecteurs + plein texte Postgres, fusion RRF.
- Génération avec un LLM local (Ollama), réponse en streaming, citations vérifiées.
- API FastAPI ; front Next.js (chat, panneau des sources, page documents).
- Corpus de démonstration d'une entreprise fictive (plusieurs centaines de documents, formats variés), généré par script.
- Banc d'évaluation : jeu de questions de référence, métriques de recherche et de réponse.

Exclu (pour l'instant) :
- Authentification et droits par document.
- Connecteurs SaaS (Google Drive, Notion, SharePoint) ; un connecteur « dossier local » seulement.
- OCR des PDF scannés.
- Déploiement en production.

## Contraintes techniques

- Windows 11, Python 3.12 (uv), Node 26, RTX 3070 8 Go, 32 Go de RAM.
- Pas de clé API payante : LLM et embeddings locaux via Ollama (`qwen2.5:7b`, `bge-m3`), derrière une interface pour passer à OpenAI ou Gemini par configuration.
- Postgres 17 + pgvector dans Docker (docker compose).
- Les tests ne dépendent ni d'Ollama ni d'un GPU : faux embedder et faux LLM déterministes. Seuls les tests d'intégration marqués `ollama` les utilisent.
- Dépôt GitHub privé, aucune trace d'IA dans les commits ni les PR.

## Définition de « terminé »

1. `bash scripts/check.sh` renvoie 0 (lint, types, tests backend, lint, types et build du front).
2. Le corpus de démonstration (≥ 500 documents, 5 formats) s'ingère avec une seule commande ; la commande affiche les nombres de documents et de passages.
3. La question « What's our refund policy? » renvoie une réponse correcte avec au moins une citation qui pointe vers le document de politique de remboursement, page ou section comprise. Preuve : requête HTTP sur l'API réelle.
4. Une question hors corpus (« Who won the 2018 World Cup? ») renvoie « je ne trouve pas cette information dans les documents », sans citation inventée.
5. Dans le navigateur, on pose une question, la réponse s'affiche en streaming, et un clic sur une citation affiche le passage source. Preuve : capture Playwright.
6. Le banc d'évaluation tourne en une commande et publie un rapport : hit@5 ≥ 0,85 sur le jeu de référence, taux de refus correct ≥ 0,8 sur les questions hors corpus.
7. La CI GitHub Actions passe sur la branche principale.

## Jalons

### J1 — Socle et outillage ✅
- Livrable : structure `backend/` (FastAPI, uv) et `frontend/` (Next.js), docker compose Postgres + pgvector, migrations Alembic, commande de vérification, script de pilotage, hooks, relecteur, CI, dépôt GitHub.
- Critères vérifiables : `bash scripts/check.sh` renvoie 0 ; le Stop hook bloque quand un test casse ; `GET /health` répond avec l'état de la base et d'Ollama.
- Commande de vérification : `bash scripts/check.sh`
- Preuve sur le produit réel : `python scripts/pilote.py health`
- Dépend de : —
- Effort conseillé : medium

### J2 — Corpus et ingestion des documents ✅
- Livrable : générateur du corpus de l'entreprise fictive ; parseurs par format ; découpage en passages avec page ou section ; tables `documents` et `chunks` ; déduplication ; CLI `ingest`.
- Critères vérifiables : tests des parseurs sur un fichier de chaque format ; tests du découpage (taille, chevauchement, métadonnées conservées) ; réingestion idempotente.
- Commande de vérification : `bash scripts/check.sh`
- Preuve sur le produit réel : `docs-assistant ingest data/corpus` sur la vraie base, nombres affichés.
- Dépend de : J1
- Effort conseillé : high (schéma de données)

### J3 — Embeddings et recherche hybride ✅
- Livrable : interface `Embedder` (Ollama, faux), colonne `vector(1024)` + index HNSW, recherche plein texte, fusion RRF, CLI `search`.
- Critères vérifiables : tests de la fusion RRF ; test d'intégration de recherche sur Postgres avec le faux embedder.
- Preuve sur le produit réel : `docs-assistant search "refund policy"` classe la politique de remboursement en premier.
- Dépend de : J2
- Effort conseillé : medium

### J4 — Génération RAG avec citations et API ✅
- Livrable : interface `LLM` (Ollama, faux), prompt avec passages numérotés, vérification des citations, refus quand le contexte ne suffit pas, `POST /chat` en streaming SSE, `GET /documents`, `GET /chunks/{id}`, `POST /documents` (upload).
- Critères vérifiables : tests de l'analyse des citations (citation inconnue retirée) ; test du refus ; test de l'API avec les faux fournisseurs.
- Preuve sur le produit réel : `python scripts/pilote.py ask "What's our refund policy?"` sur l'API lancée avec Ollama.
- Dépend de : J3
- Effort conseillé : medium

### J5 — Interface Next.js ✅
- Livrable : page de chat (streaming, citations cliquables, panneau source), page documents (liste, upload, état).
- Critères vérifiables : lint, types et build du front ; test e2e Playwright du parcours principal.
- Preuve sur le produit réel : capture Playwright du chat avec une source ouverte.
- Dépend de : J4
- Parallélisable avec : J6
- Effort conseillé : medium

### J6 — Banc d'évaluation ✅
- Livrable : jeu de référence (questions, document attendu, éléments de réponse attendus, questions hors corpus) ; CLI `eval` ; rapport Markdown (hit@k, MRR, exactitude des citations, taux de refus).
- Critères vérifiables : tests des métriques ; seuils de « terminé » atteints sur le vrai système.
- Preuve sur le produit réel : rapport `eval/rapport.md` produit par le vrai système.
- Dépend de : J4
- Parallélisable avec : J5
- Effort conseillé : medium

### J7 — Finition et vitrine ✅
- Livrable : README vitrine (schéma, captures, résultats d'évaluation), CI au vert, APPRENDRE.md complet.
- Dépend de : J5, J6
- Effort conseillé : medium

## Décisions prises (et pourquoi)

- **Recherche plein texte pondérée par l'IDF** : `ts_rank_cd` ne connaît pas la rareté des mots ; avec une requête en OU, les passages qui répètent un mot courant passaient devant celui qui contient le mot rare. Le score est la somme des IDF (BM25) des mots trouvés ; hit@5 est passé de 0,87 à 0,98 sur le banc. Alternative écartée : `pg_search` (ParadeDB), une dépendance de plus.
- **Évaluation par nom de fichier** : le jeu de référence désigne le document attendu par son nom. Un fichier déposé avec le même nom compterait comme le bon document ; acceptable pour un corpus de démonstration sans doublon de nom.
- **Pas de LangChain ni LlamaIndex** : le but est d'apprendre ce que ces frameworks cachent (découpage, embeddings, recherche, prompt, citations). Chaque brique est écrite à la main, en peu de lignes ; APPRENDRE.md indique l'équivalent LangChain pour l'entretien.
- **Ollama pour le LLM et les embeddings** : gratuit, local, aucune donnée ne sort. `bge-m3` est multilingue : une question en français peut retrouver un document anglais par les vecteurs. Le plein texte, lui, est configuré en anglais seulement (voir AUDIT.md).
- **Recherche hybride + RRF** : les embeddings seuls ratent les termes exacts (numéros de procédure, noms de produit) ; le plein texte seul rate les reformulations. RRF combine les deux sans calibrer de scores.
- **Postgres + pgvector plutôt qu'une base vectorielle dédiée** : une seule base pour les métadonnées et les vecteurs, transactions, jointures ; c'est la stack la plus courante en entreprise.
- **Corpus fictif généré par script** : aucune donnée réelle d'entreprise ; les faits des documents clés sont connus, ce qui rend l'évaluation possible.
- **Source d'un document = chemin absolu du fichier** : deux dossiers qui contiennent chacun un `README.md` donnent deux documents distincts. Revers : un dossier déplacé est vu comme de nouveaux fichiers (doublons des anciens). La suppression des documents disparus (`--prune`) est l'exercice de J2 dans APPRENDRE.md.
- **Titres de PDF détectés par la police** (gras ou plus grande que le corps), et par la numérotation pour les PDF sans style. Limite connue : un mot en gras isolé sur sa ligne peut passer pour un titre.
- **Un commit par fichier ingéré** : une erreur sur un fichier n'annule pas les autres ; seule une base injoignable arrête la passe.
- **Dépôt privé** : le passer en public pour le portfolio est une décision de l'utilisateur.

## Écarts avec le prompt d'origine (et pourquoi)

- « Se connecte à une base de données » : l'assistant lit des fichiers (upload ou dossier) et stocke tout dans Postgres. Un connecteur vers une base métier existante n'est pas prévu, car le cas décrit (politique de remboursement) vit dans des documents.
- Ajout d'un banc d'évaluation : non demandé, mais c'est la compétence la plus regardée en entretien RAG, et c'est la seule façon de prouver que le système répond juste.

---

# v2 — Audit de commercialisation

## Objectif

Répondre honnêtement à « l'application est-elle prête à être vendue ? », relever toutes les limites et les affirmations trompeuses, et dire comment corriger chacune. Corriger tout de suite celles qui sont sûres et rapides.

## Définition de « terminé »

1. `AUDIT.md` à la racine : un verdict, puis chaque constat avec sa gravité, le modèle de vente concerné (SaaS, installé chez le client, les deux), une preuve (fichier:ligne ou commande et sa sortie), la correction proposée et son effort.
2. Chaque constat a été vérifié dans le code ou sur le produit réel avant d'être écrit ; les constats non confirmés sont retirés.
3. Les corrections marquées « sûres » sont faites, chacune avec un test qui échoue avant et passe après.
4. `bash scripts/check.sh` renvoie 0 et la CI est verte sur la PR.

## Jalons

### A1 — Audit parallèle
- Livrable : trois rapports indépendants (sécurité et conformité ; qualité RAG et honnêteté des affirmations ; exploitation et produit).
- Preuve : sondes sur l'API réelle (requêtes, temps de réponse), audit des dépendances.
- Effort conseillé : high (sécurité)

### A2 — Rapport `AUDIT.md`
- Livrable : constats vérifiés, dédupliqués, classés ; plan de route vers une version vendable.
- Dépend de : A1

### A3 — Corrections sûres
- Livrable : correctifs testés des constats « sûrs », marqués corrigés dans `AUDIT.md`.
- Dépend de : A2

### A4 — Relecture et fusion
- Livrable : relecture neuve, PR, CI verte, merge ; section APPRENDRE.
- Dépend de : A3

## Décisions prises (v2)

- Modèle de vente non tranché : chaque constat indique s'il concerne le SaaS, l'installation chez le client, ou les deux.
- Seules les corrections sûres et locales sont faites (pas d'authentification complète, pas de nouvelle dépendance lourde) : les gros chantiers restent dans le plan de route.

# v3 — Contrôles de la réponse et ablation

## Objectif
Les quatre points rapides du brainstorm du 10/12/2026 : signaler ce que les sources ne soutiennent pas dans une réponse, et mesurer l'apport de chaque brique de la recherche.

## Définition de « terminé »
1. Un nombre d'une phrase absent des passages qu'elle cite produit un avertissement (« 1 080 € par an [4] » quand [4] dit 30 € par mois).
2. Une phrase qui affirme quelque chose sans citation produit un avertissement.
3. Une URL, une adresse e-mail ou un téléphone absent de tous les passages fournis est masqué, dans le flux comme dans la réponse finale. Avec `DA_TRUSTED_DOMAINS`, une URL ou une adresse d'un autre domaine est masquée même si une source la contient (cas de l'injection de l'audit).
4. `docs-assistant ablation` écrit `eval/ablation.md` : hit@k et MRR pour vecteurs seuls, mots seuls (avec et sans IDF), hybride sans IDF, hybride.
5. Les avertissements s'affichent sous la réponse dans l'interface. `bash scripts/check.sh` renvoie 0, CI verte.

## Jalons
- C1 — `core/answer_checks.py` (pur) et ses tests : nombres, phrases sans citation, contacts, masquage.
- C2 — Service et API : masquage pendant le flux, `warnings` dans l'événement `done`.
- C3 — Front : avertissements sous la réponse.
- C4 — Ablation : mode de recherche, commande, rapport.

## Décisions v3
- Les nombres et les phrases sans citation donnent un avertissement, pas un refus : un calcul juste (« 30 € × 12 = 360 € ») serait signalé à tort. Les contacts sont masqués : un faux contact est le vecteur d'hameçonnage (choix de l'utilisateur, « mixte »).
- Un contact est admis s'il figure dans un des passages fournis, pas seulement les cités : le flux part avant de connaître les citations, et l'écran ne doit pas changer d'avis. Le masquage n'arrête pas un document piégé qui contient lui-même l'adresse ; d'où la liste de domaines de confiance, optionnelle.
- Comparaison des nombres sur leurs chiffres (« 1,080 », « 1 080 » et « 1080 » sont égaux ; « 79,99 » et « 79.99 » aussi). Les nombres écrits en toutes lettres dans les passages (un à vingt, en anglais et en français) comptent.
- Le flux n'est coupé qu'entre deux mots, jamais au milieu d'une suite de chiffres : une URL ou un téléphone part entier, déjà masqué.
- Après relecture : les domaines nus (evil.example/refund), tout schéma (hxxp://, ftp://, //) et le format de téléphone nord-américain sont reconnus ; l'hôte d'une URL est lu sans requête, fragment, identifiant ni port. Un numéro local (01 23…) est lu comme français (`_LOCAL_COUNTRY_CODE`). Les noms de fichiers (handbook.pdf, Node.js) ne sont pas des domaines.
- Limite assumée : le panneau source affiche le passage tel quel, contact compris ; les adresses obfusquées (« support [at] evil [dot] com ») ne sont pas reconnues.
