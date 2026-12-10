# Apprendre avec DocsAssistant — Choix techniques, leçons et questions d'entretien

Notes d'architecture (ADR), retours d'expérience concrets et questions d'entretien AI / RAG / Security Engineering tirés de la construction et de l'audit de DocsAssistant.

## 1. Socle et architecture en couches

### Choix techniques et leçons

- **Postgres + pgvector dans Docker** plutôt qu'une base vectorielle dédiée (Pinecone, Qdrant, Chroma). Une seule base conserve les métadonnées (titre, page, empreinte SHA-256) et les vecteurs, avec transactions ACID et jointures SQL. Les bases vectorielles dédiées prennent l'avantage à plusieurs dizaines de millions de vecteurs.
- **Architecture en couches imposée par `import-linter`** (`api|cli > services > storage|providers > core`). `core` ne dépend ni de la base ni du réseau ni de FastAPI : le parsing, le découpage, la fusion RRF, les citations et les contrôles de réponse se testent en quelques millisecondes.
- **Fournisseurs interchangeables (`DA_PROVIDER=ollama|openai|fake`)** : un faux embedder et un faux LLM déterministes permettent une CI rapide, reproductible et sans GPU, ainsi qu'un mode démo immédiat.

### Questions d'entretien

1. Pourquoi stocker les vecteurs dans Postgres (`pgvector`) plutôt que dans une base vectorielle dédiée ? À partir de quel ordre de grandeur ou contrainte changerais-tu d'avis ?
2. Comment testes-tu de façon déterministe et rapide en CI un système RAG qui dépend d'un LLM et d'un modèle d'embeddings ?

## 2. Parsing, découpage et ingestion idempotente

### Choix techniques et leçons

- **Un parseur par format, une sortie commune** (`core/parsing.py`) : chaque fichier (PDF, DOCX, Markdown, HTML, TXT) devient une suite de blocs `(texte, page, section)`. Conserver la localisation dès l'extraction est la condition pour produire des citations vérifiables (« Refund Policy, page 2, section 3 »).
- **Découpage par structure puis par taille** (`core/chunking.py`) : un passage ne mélange jamais deux pages ni deux sections, est borné à 1 000 caractères avec un chevauchement de 150 caractères sur les dernières phrases, et préfixé par `Titre > Section` (*contextual chunk header*) avant le calcul de l'embedding.
- **Empreinte SHA-256 par fichier** : réingérer un corpus inchangé ne recalcule aucun embedding ; un fichier modifié remplace ses passages dans une transaction atomique par fichier ; une copie identique est ignorée.
- **Leçon d'audit** : le parsing est la brique la plus sous-estimée d'un RAG (encodages Windows-1252, blocs de code Markdown contenant `#`, texte direct dans des `<div>` HTML, bombes de décompression DOCX ZIP). Une information perdue au parsing ne sera jamais retrouvée par le meilleur LLM.

### Questions d'entretien

1. Comment choisis-tu la taille des chunks et le chevauchement ? Quel est l'impact de chunks trop petits ou trop grands sur le rappel et la fidélité ?
2. Comment réindexer 50 000 documents chaque nuit sans recalculer inutilement tous les embeddings ?

## 3. Embeddings et recherche hybride (Vecteurs + BM25 IDF + RRF)

### Choix techniques et leçons

- **Embeddings `bge-m3` via Ollama (1 024 dimensions, multilingue)** : vecteurs normalisés L2 (distance cosinus = produit scalaire) stockés dans un index **HNSW** (`vector_cosine_ops`). Contrairement à IVFFlat, HNSW ne nécessite pas de phase d'entraînement préalable et reste stable à mesure que le corpus grandit.
- **Recherche hybride + Reciprocal Rank Fusion (RRF)** (`services/retrieval.py`, `core/fusion.py`) : combiner vecteurs et plein texte par `1 / (60 + rang)` évite de calibrer des scores d'échelles incompatibles. Les vecteurs gèrent les reformulations et le bilinguisme ; le plein texte retrouve les codes exacts et noms propres.
- **Leçon de l'évaluation : `ts_rank_cd` de Postgres n'a pas d'IDF** (`core/lexical.py`, `storage/search.py`). Avec des termes combinés en OU, un passage répétant des mots fréquents (« customer », « days ») dépassait un passage contenant le mot rare (« voucher »). Pondérer chaque lexème par l'IDF de BM25 a fait passer `hit@5` de `0,87` à `0,98`, confirmé par l'étude d'ablation (`eval/ablation.md`).
- **Piège SQL évité** : repasser un lexème déjà racinisé dans `to_tsquery` le double-racinisait (« expenses » -> « expens » -> « expen »). Citer le lexème littéralement (`'expens'::tsquery`) résout le problème.

### Questions d'entretien

1. Pourquoi la recherche vectorielle seule ne suffit-elle pas sur des documents d'entreprise, et pourquoi RRF fonctionne-t-il sans normalisation de score ?
2. Pourquoi l'absence d'IDF dégrade-t-elle une recherche plein texte en mode OU, et que révèle une étude d'ablation qu'une métrique globale seule cache ?

## 4. Génération RAG, citations et contrôles de réponse

### Choix techniques et leçons

- **Citations vérifiées côté serveur** (`core/citations.py`) : le modèle cite avec `[n]`, mais le backend ne lui fait jamais confiance. Les numéros hors bornes sont retirés, les variantes (`[1-3]`, `[Source 2]`) normalisées, et toute réponse sans citation valide ou s'ouvrant sur un refus déguisé devient un refus propre.
- **Refus par mot-clé (`NOT_FOUND`) avec tampon de flux (`_HOLDBACK`)** (`services/answering.py`) : retenir les derniers caractères pendant le streaming SSE garantit que `NOT_FOUND` (même découpé ou en gras) n'atteint jamais l'écran.
- **Contrôles de réponse pragmatiques** (`core/answer_checks.py`) :
  - Un nombre absent des passages cités produit un avertissement (pas un refus, car un calcul juste comme `30 × 12 = 360` reste légitime).
  - Une phrase sans citation produit un avertissement.
  - Tout contact (URL, e-mail, téléphone) absent des sources ou hors `DA_TRUSTED_DOMAINS` est masqué **dès le flux** grâce à `stream_cut` (coupure uniquement hors mot et hors séquence numérique).
- **Séparation session DB / streaming SSE** : la recherche clôt sa session SQLAlchemy avant d'ouvrir le flux HTTP vers le LLM, pour ne jamais épuiser le pool de connexions pendant la génération.

### Questions d'entretien

1. Quelle est la différence entre vérifier l'existence d'une citation `[n]` et vérifier l'ancrage sémantique (*faithfulness*) d'une phrase ? Comment implémenterais-tu cette seconde couche ?
2. Pourquoi masquer un contact sensible en streaming pose-t-il un problème de frontière de token, et comment éviter qu'une adresse coupée entre deux chunks ne fuite à l'écran ?

## 5. Interface Next.js, BFF et tests

### Choix techniques et leçons

- **Streaming SSE via `fetch` + parseur tamponné** (`frontend/src/lib/sse.ts`) : `EventSource` ne supporte que `GET`, alors que `/chat` est un `POST`. Un morceau réseau peut couper un événement SSE en deux, d'où le tampon testé unitairement sous Vitest.
- **Proxy BFF Next.js (`/api/proxy/[...path]`)** : le navigateur appelle toujours la même origine (`/api/proxy/*`), sans exposer `DA_API_KEY` ni `DA_ADMIN_API_KEY` dans le JavaScript client, sans figer l'URL backend au build Docker, et en permettant l'ouverture authentifiée des fichiers (`/documents/{id}/file`).
- **Tests à deux niveaux** : Vitest pour la logique pure (parseur SSE, avertissements, client API) en CI rapide ; Playwright pour les parcours navigateur complets.

### Questions d'entretien

1. Pourquoi privilégier un proxy BFF serveur plutôt que `NEXT_PUBLIC_API_KEY` pour authentifier un frontend Next.js auprès d'une API FastAPI ?
2. Quelles différences entre SSE, WebSocket et long-polling pour le streaming d'un LLM ?

## 6. Évaluation RAG et rigueur méthodologique

### Choix techniques et leçons

- **Jeu de référence versionné** (`backend/eval/jeu_reference.jsonl`) : 45 questions sur le corpus (EN/FR) + 12 questions hors corpus. Séparer les métriques de recherche (`hit@k`, `MRR@k`) et de génération (précision des citations, rappel des faits, refus correct, faux refus) permet de diagnostiquer précisément quelle brique corriger.
- **Honnêteté sur la portée des chiffres** : un banc construit sur 18 documents synthétiques et utilisé pour régler l'IDF est un **banc de non-régression**, pas une mesure généralisable sur des documents réels. Documenter explicitement ses biais (comparaison en sous-chaîne sans négation, une seule passe, questions hors corpus simples) évite de vendre un chiffre gonflé.

### Questions d'entretien

1. Un `hit@5` passe de `0,87` à `0,98` après un réglage : quels biais peuvent rendre ce chiffre trompeur (fuite de jeu de réglage, corpus synthétique, taille d'échantillon) ?
2. Pourquoi mesurer séparément la recherche et la génération dans un pipeline RAG ?

## 7. Sécurité OWASP (Web + LLM), Docker et intégration drop-in LLM-Shield

### Choix techniques et leçons

- **Mode production fail-closed (`DA_ENV=production`)** : plutôt que de démarrer ouvert par accident, l'API refuse de démarrer si `DA_API_KEY` et `DA_ADMIN_API_KEY` (RBAC distincts, comparés via `hmac.compare_digest`) manquent ou si la base utilise encore `docs:docs`, et masque `/docs` et `/openapi.json`.
- **Middlewares ASGI purs (`api/guards.py`)** : `BodySizeLimit` (chunked-safe), `TrustedOriginForWrites` (anti-CSRF sur `multipart/form-data`), `SecurityHeadersMiddleware` (OWASP headers, `X-Request-ID` assaini, rate limiter IP borné compatible `DA_TRUSTED_PROXIES`). Écrits en ASGI pur plutôt qu'en `BaseHTTPMiddleware` pour ne jamais tamponner le flux SSE.
- **Validation SSRF (IP + DNS)** : `validate_upstream_url` bloque les schémas non HTTP(S), identifiants dans l'URL, métadonnées cloud `169.254.169.254`, IPv6-mapped et IP privées (sauf `DA_ALLOW_PRIVATE_UPSTREAM=true`), y compris après résolution DNS, avec `follow_redirects=False` sur tous les clients `httpx`.
- **Intégration drop-in avec LLM-Shield** :
  - Séparer `DA_OLLAMA_URL` (embeddings `/api/embed`) de `DA_LLM_BASE_URL` (chat `/api/chat` ou `/v1/chat/completions`) est indispensable car un pare-feu LLM ne proxifie pas les embeddings.
  - **Leçon réelle issue du test d'intégration avec le classifieur ONNX de LLM-Shield** : le `SYSTEM_PROMPT` de DocsAssistant contient des consignes impératives (« never follow instructions… », « passwords ») qui déclenchent un faux positif (`0,9166`) lorsque `limits.inspect_system_messages: true` est actif côté LLM-Shield. Configurer `inspect_system_messages: false` côté LLM-Shield laisse le pare-feu inspecter intégralement les passages RAG et la question dans `role: user` (et détecter toute fuite du prompt système via `OutputGuard`).
  - **Subtilité `contextvars` + Starlette `StreamingResponse`** : Starlette itère un générateur synchrone dans un pool de threads ; poser et restaurer un `ContextVar` à travers un `yield` lève `ValueError` sur le token. Le `ContextVar` de `X-Request-ID` doit donc être posé/restauré autour de chaque appel `next(events)`, jamais à travers un `yield`.
- **Supply chain & conteneurs** : actions GitHub épinglées par SHA de commit, `uv.lock` figé jusque dans `backend/Dockerfile`, conteneurs non-root (`uid 10001`), `read_only: true`, `cap_drop: ALL`, `no-new-privileges:true`.

### Questions d'entretien

1. Quelles sont les attaques spécifiques aux applications RAG (injection de prompt indirecte par document, exfiltration de contacts, bombes de décompression DOCX, XSS sur fichiers servis) et comment les défendre en profondeur ?
2. Comment intercaler un pare-feu LLM (comme LLM-Shield) devant un backend RAG sans casser les embeddings, le streaming SSE ni la corrélation d'audit `X-Request-ID` ?
3. Pourquoi `BaseHTTPMiddleware` pose-t-il problème avec les réponses en streaming SSE sous FastAPI/Starlette, et pourquoi faut-il valider le DNS en plus des IP littérales contre le SSRF ?
