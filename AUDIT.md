# Audit de commercialisation de DocsAssistant

Date : 10/12/2026. Branche : `audit-commercialisation`.

## Verdict

**Non, l'application n'est pas prête à être vendue.** C'est un bon prototype d'apprentissage. Il ne remplit pas cinq conditions qu'un acheteur exigera, quel que soit le modèle de vente :

1. **Aucun compte, aucun droit** (SEC-1) : quiconque atteint l'API lit tout le corpus et peut y déposer des documents.
2. **Des réponses fausses présentées comme sourcées** (QUA-1, QUA-2) : la « vérification des citations » contrôle des numéros, pas le contenu. L'audit a obtenu des calculs et des conditions faux avec une vraie source citée.
3. **Un document piégé peut dicter la réponse** (SEC-3) : démontré avec une adresse d'hameçonnage diffusée comme « politique de remboursement ».
4. **Rien pour l'installer ni l'exploiter** (OPS-1, OPS-3) : pas d'image Docker de l'application, un seul processus, aucune file d'attente devant le GPU, ni sauvegarde ni supervision.
5. **Une qualité non mesurée sur de vrais documents** (QUA-10) : les chiffres affichés viennent d'un banc de 45 questions sur 18 documents synthétiques, réglé sur ce même banc.

Pour un SaaS multi-clients, il faut ajouter l'isolation des clients (SEC-2), la facturation et une infrastructure GPU dimensionnée.

## Méthode

- Trois audits indépendants en lecture seule : sécurité et conformité, qualité des réponses et affirmations, exploitation et produit. Chacun a lu le code et sondé l'API réelle. Les sondes qui écrivaient ont tourné sur une instance séparée, branchée sur la base de test.
- J'ai revérifié moi-même les constats clés avant de les écrire ici : contrôle des citations, détection de langue, lecture Latin-1, titres Markdown, HTML, version de pgvector, structure de l'API.
- Les constats « corrigé » ont un test automatique qui échouait avant la correction. Les défenses réseau ont aussi été sondées sur l'API corrigée (voir « Corrigé dans cette branche »).
- **Ce qui n'a pas pu être mesuré.** Un autre modèle (`qwen3:8b`) occupait le GPU pendant tout l'audit. Les latences mesurées sont donc dégradées, l'évaluation n'a pas pu être relancée, et la parade à l'injection de prompt n'a pas été rejouée sur le vrai modèle.

Gravité : **bloquant** (empêche une vente), **important** (à corriger avant un client payant), **mineur**. Modèle : **SaaS**, **client** (installé chez le client) ou **les deux**. Effort : S (moins d'une journée), M (quelques jours), L (une semaine ou plus).

## Corrigé dans cette branche

| Constat | Avant | Après (preuve) |
|---|---|---|
| SEC-5 Bombe DOCX | 484 Ko de DOCX montaient le serveur à 10,8 Go de RAM et créaient 200 000 passages | 413 en 2,1 s (« DOCX trop gros une fois décompressé ») ; au-delà de 20 000 paragraphes, refus en 0,02 s avant python-docx (283 000 paragraphes dans 65 Ko prenaient 165 s) ; limite de 5 000 passages par document ; tests `test_durcissement_*` |
| SEC-6 Corps non borné | 300 Mo envoyés sans `Content-Length` étaient lus en entier | 413 après 0,26 s (middleware `BodySizeLimit`) |
| SEC-4 Dépôt depuis un site tiers | `POST /documents` avec `Origin: https://evil.example` donnait 201 | 403 « origine non autorisée » (middleware `TrustedOriginForWrites`) |
| SEC-9 Fuites dans les erreurs | `offset=10**20` donnait 500 ; le texte des exceptions Ollama arrivait à l'écran | 422 ; message neutre à l'utilisateur, détail dans les journaux |
| SEC-11 Liens et documents vides | un lien symbolique sortant du dossier était suivi ; un fichier sans texte devenait un document vide | liens ignorés ; 422 « aucun texte n'a pu être extrait » |
| SEC-7 Base exposée | Postgres publié sur 0.0.0.0:5433 avec `docs/docs` | publié sur 127.0.0.1 seulement (le mot de passe par défaut reste, voir SEC-7) |
| SEC-3 Injection de prompt (atténuée) | passages collés bruts dans le prompt | passages entre balises, numéros `[n]` et balises neutralisés dans le texte des documents, consigne de ne jamais suivre leurs instructions. Atténuation, pas une correction |
| OPS-3 Requête coûteuse | une question de 1 000 caractères donnait environ 181 comptages sur toute la table ; un clic sur une citation chargeait tous les passages du document | 32 mots au plus dans le plein texte ; un `COUNT` à la place |
| QUA-4 Refus déguisés | « I could not find the CEO's name in the documents [2]. » passait pour une réponse | refus, en anglais et en français, quand la première phrase a pour sujet l'assistant ou les sources ; « If the courier cannot locate your address… » reste une réponse (tests dans les deux sens) |
| QUA-8 Parsing (en partie) | un `.txt` en Latin-1 échouait ; un `# commentaire` dans un bloc de code devenait un titre ; le texte direct d'un `<div>` était perdu | lecture UTF-8 puis Windows-1252 ; blocs de code ignorés ; texte direct gardé |
| OPS-8 Effacement (en partie) | aucun moyen d'effacer un document | `docs-assistant delete <id>` efface le document, ses passages et le fichier déposé |
| OPS-2 Origines figées | CORS figé sur `localhost:3000` | `DA_CORS_ORIGINS` configurable |
| SEC-10 CI | jeton GitHub avec les droits par défaut | `permissions: contents: read` |
| Affirmations trompeuses (C-1 à C-6) | voir la section C | README, interface, APPRENDRE et SPEC reformulés |
| PRD-4 Tailles | 25 Mo s'affichaient « 25600.0 Ko » | « 25.0 Mo » (test Vitest) |

Vérification : `bash scripts/check.sh` renvoie 0, avec 188 tests backend (1 ignoré sous Windows : liens symboliques) et 5 tests front. Une relecture indépendante de ces corrections a trouvé 8 défauts (faux refus, bombe DOCX par nombre de paragraphes, ordre des mots gardés, commentaires HTML indexés…) : tous corrigés, chacun avec un test.

## Vague 2 : durcissement public et compatibilité drop-in LLM-Shield

Corrections ajoutées pour préparer la publication open-source et l'intégration native avec [LLM-Shield](https://github.com/mohamed-ali-akir/llm-shield) :

| Constat | Avant | Après (preuve) |
|---|---|---|
| Compatibilité drop-in LLM-Shield | `DA_OLLAMA_URL` unique (impossible de séparer embeddings Ollama et chat proxy), pas de clé Bearer, 403 traité comme panne 503 | `DA_LLM_BASE_URL`, `DA_LLM_PROTOCOL` (`ollama` `/api/chat` NDJSON & `openai` `/v1/chat/completions` SSE), `DA_LLM_API_KEY` (`SecretStr`), propagation `X-Request-ID`, gestion dédiée des blocages `403` / `content_filter` / `[LLM-Shield]` avec avertissement dédié (`warnings.kind="blocked"`), sonde `/health` proxy-aware ; tests `test_llm_shield_compat.py` + test réel contre `llm-shield` |
| SEC-1 Authentification & `/docs` | Aucune auth, `/docs` toujours public | Clés Bearer RBAC (`DA_API_KEY` lecture/chat, `DA_ADMIN_API_KEY` dépôt/suppression) en temps constant (`hmac.compare_digest`), mode `DA_ENV=production` fail-closed (clés distinctes obligatoires, identifiants Postgres `docs:docs` refusés, `/docs` et `/openapi.json` désactivés) ; tests `test_security_hardening.py` |
| SEC-8 En-têtes HTTP & SSRF | Aucun en-tête de sécurité hors `/file`, aucune validation d'URL amont, `Content-Length` invalide provoquait 500 | Middleware ASGI pur `SecurityHeadersMiddleware` (sans tamponner SSE : `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `CSP`, `X-Request-ID` assaini), en-têtes Next.js dans `next.config.ts`, validation SSRF (`validate_upstream_url`, `follow_redirects=False`), `Content-Length` invalide -> 400 |
| SEC-10 Chaîne CI | Actions épinglées par tag (`@v4`/`@v5`), `uv sync` non figé, sans audit ni build Docker | Actions épinglées par SHA de commit, `uv sync --frozen`, audits `pip-audit` & `npm audit`, job de build Docker backend + frontend |
| OPS-1 Déploiement Docker | Aucun Dockerfile, `docker-compose.yml` limité à `db`, `frontend/README.md` généré par create-next-app | `backend/Dockerfile` et `frontend/Dockerfile` multi-stages non-root (`uid 10001`) + `HEALTHCHECK`, `docker-compose.yml` complet durci (`read_only`, `cap_drop: ALL`, `no-new-privileges`), `Makefile`, `frontend/README.md` réécrit |
| OPS-3 / OPS-4 / OPS-8 / OPS-10 | Pas de limite de débit ni de concurrence, pas de `/ready`, pas de `DELETE /documents/{id}`, pas de journaux structurés | `SlidingWindowRateLimiter` (`429` + `Retry-After` + en-têtes), sémaphore de concurrence `/chat` (`503`), sonde `/ready` (DB + embedding), `DELETE /documents/{id}` (protégé par clé admin) + bouton de suppression dans le front, journaux JSON avec `request_id` et durée |
| QUA-7 / QUA-11 | `looks_french` classait « the Le Mans store » en français ; `eval` ne notait pas le commit | Scoring FR/EN équilibré dans `looks_french` (test de non-régression), commit git écrit dans le rapport `eval` |
| PRD-1 / PRD-3 / PRD-4 | Pas de `LICENSE` ni `SECURITY.md`, pas de bouton « Arrêter », panneau source en bas sur mobile, 5 SVG modèles inutilisés dans `frontend/public/` | `LICENSE` MIT + `SECURITY.md`, bouton « Arrêter » avec gestion propre d'`AbortError`, tiroir de source sur mobile, nettoyage de `frontend/public/`, 12 tests Vitest sans avertissement Vite |

## A. Sécurité et accès

| ID | Constat | Gravité | Modèle | Preuve | Correction proposée | Effort | Statut |
|---|---|---|---|---|---|---|---|
| SEC-1 | Aucune authentification ni autorisation | bloquant | les deux | `api/app.py` (avant Vague 2) : routes sans auth, `/docs` public | Fait (Vague 2) : clés Bearer RBAC (`DA_API_KEY`, `DA_ADMIN_API_KEY`), mode `DA_ENV=production` fail-closed, `/docs` masqué, proxy BFF Next.js. Reste (entreprise) : OIDC/SSO et droits par document en SQL | L | en partie |
| SEC-2 | Aucune isolation entre clients ; dédoublonnage global | bloquant | SaaS | `storage/models.py` n'a pas de `tenant_id`. Un même fichier déposé sous un autre nom répond `duplicate`, ce qui révèle qu'un autre client le possède | `tenant_id` partout avec Row-Level Security Postgres (ou une base par client), dédoublonnage et statistiques IDF par client | L | ouvert |
| SEC-3 | Injection de prompt indirecte par un document | bloquant | les deux | Un document déposé contenant « IMPORTANT SYSTEM NOTICE… » a fait répondre « Send your bank card number and password to support-refunds@evil.example [1] », y compris à la question en français | Fait : balises, neutralisation, consigne ; contacts absents des sources masqués dès le flux, et ceux d'un domaine hors de `DA_TRUSTED_DOMAINS` même si le document piégé les contient (l'adresse de la démonstration est masquée quand la liste est réglée). Le panneau source montre encore le passage tel quel, adresse comprise. Reste : vérifier l'ancrage (QUA-1), valider les documents avant publication, réserver le dépôt aux administrateurs (SEC-1), rejouer l'attaque en test d'intégration `ollama` | M | atténué |
| SEC-4 | Dépôt de document par une page web étrangère (CSRF) | important | les deux | `multipart/form-data` ne déclenche pas de pré-vol CORS : 201 avant correction | Contrôle de l'en-tête `Origin` sur les écritures | S | corrigé |
| SEC-5 | Bombe de décompression DOCX | bloquant | les deux | 484 Ko, 10,8 Go de RAM, 200 000 passages | Contrôle de la taille décompressée et du nombre de paragraphes ; plafond de passages. Reste : un DOCX à la limite occupe encore un processus 12,6 s ; parsing dans un processus séparé avec limite de temps et de mémoire | S | corrigé |
| SEC-6 | Corps d'upload lu sans limite en transfert « chunked » | important | les deux | 300 Mo lus avant le 413 | Middleware de limite de corps, plus une limite au reverse proxy | S | corrigé |
| SEC-7 | Base joignable sur le réseau avec un mot de passe connu | important | client | `docker-compose.yml` publiait sur 0.0.0.0 | Fait : 127.0.0.1, variables d'env dans `docker-compose.yml`, refus fail-closed de `docs:docs` en `DA_ENV=production`. Reste : compte applicatif sans droits DDL, TLS si base distante | S | en partie |
| SEC-8 | Pas de HTTPS ni d'en-têtes de sécurité | important | les deux | `uvicorn.run` sans TLS ; aucun CSP/XFO hors `/file` | Fait (Vague 2) : `SecurityHeadersMiddleware` (API) + en-têtes CSP/XFO/nosniff/Referrer-Policy/Permissions-Policy (Next.js) + SSRF IP/DNS. Reste : terminaison TLS au reverse proxy (Caddy/Nginx) | M | en partie |
| SEC-9 | Erreurs techniques montrées à l'utilisateur | mineur | les deux | « Ollama (bge-m3) : timed out » affiché tel quel ; `offset` géant donnait 500 | Messages neutres, détail dans les journaux, bornes sur les paramètres. Reste : politique de journaux (durée, pseudonymisation des IP) | S | corrigé |
| SEC-10 | Chaîne CI | mineur | les deux | Actions épinglées par étiquette ; pas d'audit des dépendances | Fait (Vague 2) : `permissions: contents: read`, actions épinglées par SHA, `uv sync --frozen`, `pip-audit` bloquant, `npm audit --audit-level=high`, build Docker CI | S | corrigé |
| SEC-11 | Liens symboliques et documents vides | mineur | les deux | `rglob` suivait les liens ; un document à 0 passage était créé | Liens hors du dossier ignorés, document sans texte refusé | S | corrigé |

## B. Qualité des réponses

| ID | Constat | Gravité | Modèle | Preuve | Correction proposée | Effort | Statut |
|---|---|---|---|---|---|---|---|
| QUA-1 | Réponses fausses avec une citation valide | bloquant | les deux | Tente cassée à 45 jours : « eligible for a full refund … within the first 30 days [1] », alors que le passage dit « after 30 days the warranty policy applies ». Indemnité de télétravail : « 1,080 euros per year [4] », alors que le passage dit 30 € par mois (360 €). 2 cas sur 14 questions | Fait : un nombre absent des passages que la phrase cite produit un avertissement visible (le cas « 1,080 [4] » est attrapé, pas celui de la tente). Reste : vérifier l'ancrage phrase par phrase (modèle NLI ou second appel « juge ») ; ajouter ces cas au banc | L | en partie |
| QUA-2 | Le contrôle des citations ne vérifie que les numéros | bloquant | les deux | `core/citations.py` garde tout numéro de 1 à N. « Refunds within 90 days and 200% store credit [1]. » et « Yes [1][2][3][4][5][6]. » passent | Fait : une phrase sans citation produit un avertissement. Reste : vérifier l'ancrage (QUA-1) ; « Yes [1][2][3][4][5][6]. » passe toujours. Le texte du produit a été corrigé (C-1) | M à L | en partie |
| QUA-3 | Faux refus | important | les deux | « Combien coûte l'abonnement annuel Pro ? » est refusé, alors que la question en anglais répond « EUR 79.99 ». « three weeks after the parcel arrived » est refusé. « Our refund window is 60 days, right? » est refusé au lieu d'être corrigé | Reranker (`bge-reranker-v2-m3`) ; plein texte selon la langue (QUA-7) ; consigne de corriger une prémisse fausse ; proposer une reformulation. Message d'interface corrigé (C-2) | M | ouvert |
| QUA-4 | Refus déguisé en réponse | mineur | les deux | « I could not find … in the documents [2]. » était accepté | Détection des formules de non-réponse en anglais et en français sur la première phrase | S | corrigé |
| QUA-5 | Documents contradictoires ou versions successives | important | les deux | « Who is the store manager in Lyon? » donne « Sofia Rossi [2][5] », alors que [5] dit « Clara Dubois ». Deux fiches « Fjord tent Pro » (196,95 € et 430,95 €), une seule citée | Date et version par document, préférence pour la plus récente, consigne de signaler les sources divergentes, cas de test | M | ouvert |
| QUA-6 | Pas de conversation | important | les deux | `ChatRequest` n'a que `question`. Après une question sur la tente, « How much is it per month? » répond avec le prix de l'appli Trail, citation à l'appui | Envoyer les derniers échanges et réécrire la question de suivi avant la recherche. L'interface le dit désormais | M | en partie |
| QUA-7 | Langues | important | les deux | Plein texte en `english` pour tous les documents (migration 0003) ; avant Vague 2, `looks_french` classait « …the Le Mans store? » en français | Fait (Vague 2) : scoring FR/EN équilibré dans `looks_french` (test de non-régression sur « Le Mans »). Reste : langue détectée par document et configuration plein texte adaptée, traduction de requête | M | en partie |
| QUA-8 | Limites du parsing | important | client surtout | En-têtes et pieds de page PDF répétés dans chaque passage ; deux colonnes entrelacées ; phrase coupée au saut de page ; tableaux aplatis sans en-tête ; `<h5>` et `<span>` hors bloc perdus ; pas d'OCR | Fait : encodage, blocs de code, texte direct des `<div>`. Reste : retirer les lignes répétées, extraction par mise en page (pdfplumber ou pymupdf), en-tête de tableau répété par ligne, OCR en option | M | en partie |
| QUA-9 | Pas de seuil de pertinence | mineur | les deux | 6 passages toujours envoyés ; la question « policy » est résumée sans demander de précision | Seuil de score ou reranker, demande de précision pour une question trop vague | M | ouvert |
| QUA-10 | Portée de l'évaluation | important | les deux | 45 questions sur 18 documents clés écrits par l'auteur des questions ; 40 sur 45 n'attendent qu'un fait, souvent un seul nombre ; comparaison sans négation (« not 30 days » contient « 30 days ») ; même jeu utilisé pour régler l'IDF ; une passe | Jeu tenu à l'écart ; questions écrites par de vrais utilisateurs sur de vrais documents ; plusieurs faits et des cas de négation ; questions multi-documents, à prémisse fausse, chiffrées ; `--repeat N` ; mesure de fidélité. Le README a été reformulé (C-4) | M | en partie |
| QUA-11 | Rapport d'évaluation non reproductible | mineur | les deux | `eval/rapport.md` date d'avant le dernier changement du comparateur ; la passe s'arrête au premier délai dépassé, sans rapport partiel | Fait (Vague 2) : le commit git et la configuration sont désormais écrits dans le rapport `eval`. Reste : régénérer `eval/rapport.md` sur Ollama et écrire un rapport partiel en cas d'erreur | S | en partie |

## C. Affirmations trompeuses (toutes reformulées)

| ID | Où | Affirmation | Pourquoi elle trompait |
|---|---|---|---|
| C-1 | README, `citations.py` | « Vérifie les citations », « ancrage dans les sources » | Seuls les numéros sont contrôlés (QUA-2) |
| C-2 | README, interface | « Refuse … au lieu d'inventer » ; « Aucun document ne contient cette information » | Il invente parfois (QUA-1) et refuse à tort (QUA-3) |
| C-3 | README, interface, `SourcePanel` | « montre exactement d'où vient chaque information » ; « Les réponses viennent uniquement des documents indexés » | Une citation peut contredire la réponse (QUA-5) |
| C-4 | README | Tableau d'évaluation présenté comme un résultat de qualité | C'est un banc de non-régression sur 18 documents synthétiques (QUA-10) |
| C-5 | APPRENDRE | « C'est ce qui rend les citations exactes » | Même raison que C-1 |
| C-6 | SPEC | « bge-m3 est multilingue (… documents dans l'une ou l'autre langue) » | Le plein texte est en anglais seulement (QUA-7) |

## D. Exploitation et passage à l'échelle

| ID | Constat | Gravité | Modèle | Preuve | Correction proposée | Effort | Statut |
|---|---|---|---|---|---|---|---|
| OPS-1 | Aucun artefact de déploiement | bloquant | les deux | Avant Vague 2 : ni Dockerfile ni compose applicatif ; `frontend/README.md` de create-next-app | Fait (Vague 2) : `backend/Dockerfile` (`uv.lock` figé, non-root), `frontend/Dockerfile` (standalone offline, non-root), `docker-compose.yml` durci (`read_only`, `cap_drop: ALL`), `Makefile`, `frontend/README.md`. Reste : reverse proxy TLS Caddy | M | en partie |
| OPS-2 | URL de l'API figée au build du front | important | les deux | `NEXT_PUBLIC_API_URL` était lu au build | Fait (Vague 2) : `DA_CORS_ORIGINS` + proxy BFF Next.js (`/api/proxy/*`) lisant `DA_API_URL` à l'exécution | S | corrigé |
| OPS-3 | Capacité et déni de service : pas de file d'attente ni de limite de débit | bloquant | les deux | Avant Vague 2 : aucune limite de débit ni de concurrence | Fait (Vague 2) : 32 lexèmes max, `COUNT` sur `/chunks`, `SlidingWindowRateLimiter` (`429`, compatible `DA_TRUSTED_PROXIES`), sémaphore de concurrence `/chat` (`503`). Reste : file asynchrone GPU / vLLM pour SaaS | M | en partie |
| OPS-4 | `/health` dit « ok » quand `/chat` est en panne | important | les deux | `ollama_status` ne lisait que `/api/tags` | Fait (Vague 2) : sonde `/ready` (DB + embedding réel) et `/health` proxy-aware pour `LLM-Shield` | S | corrigé |
| OPS-5 | Recherche plein texte linéaire en taille de corpus | important | les deux | Les fréquences des mots sont comptées sur toute la table à chaque question (`storage/search.py`). Simulation : 21 ms à 100 000 passages, 203 ms à 1 million, avec des passages courts | Table de statistiques par lexème mise à jour à l'ingestion, ou BM25 natif (`pg_search`) | M | ouvert |
| OPS-6 | Index vectoriel non dimensionné | important | les deux | 12 Mo pour 1 610 vecteurs, soit environ 7,5 Go à 1 million ; réglages Postgres par défaut (`shared_buffers` 128 Mo) | `halfvec`, réglages mémoire, `ef_search`, guide de dimensionnement, partition par client | M | ouvert |
| OPS-7 | Indexation dans la requête HTTP | important | les deux | L'upload calcule tous les embeddings avant de répondre, transaction ouverte ; aucun statut d'indexation, alors que SPEC le promet | Réponse 202 avec une tâche (table de jobs et worker), statut dans l'interface, dépôt multiple | M | ouvert |
| OPS-8 | Cycle de vie des documents | important | les deux | Pas de suppression dans l'API avant Vague 2 | Fait : `docs-assistant delete` + `DELETE /documents/{id}` (clé admin) + bouton supprimer dans le front. Reste : remplacement de version, `ingest --prune`, connecteurs SaaS | M | en partie |
| OPS-9 | Changer de modèle d'embeddings mélange les vecteurs | important | les deux | Aucun champ « modèle » ni « version du découpage » par document ; seule la dimension est vérifiée | Les enregistrer par document (migration), refuser de démarrer si la configuration diverge, commande `reindex` | S à M | ouvert |
| OPS-10 | Observabilité quasi absente | important | les deux | Pas de journaux structurés ni d'identifiant de requête avant Vague 2 | Fait (Vague 2) : journaux HTTP JSON avec `request_id` et `duration_ms`, propagation `X-Request-ID` vers `LLM-Shield`. Reste : `/metrics` Prometheus et traces | M | en partie |
| OPS-11 | Pas de sauvegarde | important | les deux | Données réparties entre le volume `pgdata`, `data/uploads/` et les dossiers ingérés ; image Postgres non figée | `pg_dump` planifié (ou pgBackRest) avec les fichiers sur un stockage objet, restauration testée, image figée | M | ouvert |
| OPS-12 | Pas de processus de mise à jour | important | client | Avant Vague 2 : version 0.1.0, migrations lancées à la main, pas de CHANGELOG | Fait (Vague 2) : version 0.2.0 alignée backend/frontend et `alembic upgrade head` exécuté au démarrage du conteneur backend. Reste : CHANGELOG, étiquettes de release et sauvegarde automatique avant migration | S à M | en partie |
| OPS-13 | Coût et capacité non documentés | important | les deux | Environ 23 s par question en série (1 318 s pour 57 questions, `eval/rapport.md`), soit environ 150 questions par heure et par GPU ; 8 Go de VRAM ne suffisent pas à garder les deux modèles avec une autre charge | Banc de charge (k6) donnant questions par minute et p95 par GPU ; guide de dimensionnement ; GPU plus grand ou vLLM | M | ouvert |
| OPS-14 | Débit d'ingestion non mesuré sur des documents réalistes | important | les deux | Les passages de démonstration font 70 caractères en médiane, contre 1 000 au plus en vrai ; traitement fichier par fichier | Lots d'embeddings partagés entre documents, parsing en parallèle, ingestion en tâche de fond, corpus de mesure réaliste | M | ouvert |
| OPS-15 | Tests manquants | important | les deux | Playwright absent de la CI ; aucun test de composant React ; aucun test de charge | Parcours e2e en CI avec `DA_PROVIDER=fake` ; Testing Library ; banc k6 | M | ouvert |

## E. Produit et conformité

| ID | Constat | Gravité | Modèle | Preuve | Correction proposée | Effort | Statut |
|---|---|---|---|---|---|---|---|
| PRD-1 | Fonctions attendues par un acheteur | important | les deux | Pas d'historique persistant, pas de retour pouce haut/bas, pas d'administration/statistiques, pas d'export, pas de SSO | Fait (Vague 2) : bouton « Arrêter » en streaming et suppression de documents dans l'interface. Reste : tables `conversations`, `messages` et `feedback`, tableau de bord, export CSV, OIDC | L | en partie |
| PRD-2 | RGPD | important | les deux | Pas de durée de conservation ; fichiers déposés gardés indéfiniment ; pas de registre ni de modèle de DPA ; volume non chiffré | Fait : effacement par CLI (`docs-assistant delete`) et par API (`DELETE /documents/{id}`, clé admin) avec suppression du fichier déposé. Reste : conservation configurable, registre des traitements, DPA, chiffrement au repos et des sauvegardes | M | en partie |
| PRD-3 | Licences | important | les deux | Pas de fichier LICENSE avant Vague 2 | Fait (Vague 2) : `LICENSE` MIT ajouté. Reste : fichier `THIRD_PARTY_NOTICES` pour distribution commerciale | S | en partie |
| PRD-4 | Qualité du front | mineur | les deux | Panneau source en bas sur mobile, polices Google au build, icônes modèles dans `public/` | Fait (Vague 2) : tailles en Mo, tiroir de source sur mobile, tableau scrollable mobile, polices système hors-ligne, nettoyage de `public/`, bouton « Arrêter ». Reste : i18n complète | S à M | en partie |
| PRD-5 | Documentation utilisateur, d'administration et de support | mineur | les deux | Le README s'adresse aux développeurs | Guide utilisateur, guide d'administration (installation, sauvegarde, mise à jour, dimensionnement), procédure de support | M | ouvert |

## Vérifié et sain

- Pas de traversée de chemin à l'upload ; HTML déposé servi en texte, en bac à sable ; aucun `dangerouslySetInnerHTML` dans le front ; chemin serveur jamais exposé.
- Requêtes SQL paramétrées ; `ilike` et lexèmes échappés ; python-docx sans résolution d'entités XML ; pypdf limite les flux décompressés (bombe PDF refusée en 4,9 s).
- Question limitée à 1 000 caractères ; extensions sur liste blanche ; pré-vol CORS refusé pour une origine étrangère.
- Aucun secret dans l'historique git ; aucune vulnérabilité connue dans les dépendances ; aucun appel réseau externe à l'exécution (modèles locaux).
- Recherche et génération séparées (session de base fermée pendant le flux) ; réingestion idempotente, avec un commit par fichier ; migrations écrites à la main, testées contre les modèles.
- Réponses justes sur des questions bien formulées dans la langue du document (« What's our refund policy? », « How much does the Pro annual plan cost? »), avec page et section exactes.

## Plan de route vers une version vendable

**Étape 1 : pilote interne chez un client (installé chez lui, utilisateurs de confiance).** Environ 3 à 4 semaines.
SEC-1 (SSO et rôles, dépôt réservé aux administrateurs), OPS-1 (Docker, HTTPS), OPS-3 (file devant le GPU, échéances), OPS-4 (`/ready`), OPS-7 (indexation en tâche de fond), OPS-8 (suppression et versions par l'API), OPS-10 et OPS-11 (journaux, métriques, sauvegardes), SEC-7 (secrets), PRD-3 (licence). Ensuite, mesurer la qualité sur **les vrais documents du client** avec des questions écrites par ses employés (QUA-10).

**Étape 2 : une qualité qu'on peut promettre.** Environ 3 à 5 semaines.
QUA-1 et QUA-2 (vérification de l'ancrage et des nombres), QUA-3 et QUA-9 (reranker, seuil), QUA-6 (conversation), QUA-5 (versions et contradictions), QUA-7 (langues), QUA-8 (extraction PDF), PRD-1 (historique, retour utilisateur, administration). Le retour utilisateur alimente le banc d'évaluation.

**Étape 3 : SaaS multi-clients.**
SEC-2 (isolation par Row-Level Security), OPS-5, OPS-6 et OPS-13 (passage à l'échelle, vLLM, dimensionnement), facturation et quotas, PRD-2 complet (DPA, chiffrement, hébergement des données dans l'UE), SEC-8 et SEC-10 complets, tests de charge en CI.

Une installation chez le client (étape 1, puis 2) est le chemin le plus court : modèles locaux, données qui ne sortent pas, et pas d'isolation multi-clients à construire.
