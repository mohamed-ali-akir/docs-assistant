# Sécurité

## Posture de sécurité

DocsAssistant est conçu pour fonctionner en local ou derrière un pare-feu applicatif et un reverse proxy HTTPS :

- **Mode production fail-closed (`DA_ENV=production`)** : l'API refuse de démarrer si `DA_API_KEY` ou `DA_ADMIN_API_KEY` manquent, si les deux clés sont identiques, ou si `DA_DATABASE_URL` conserve les identifiants de développement (`docs:docs`). Swagger/OpenAPI (`/docs`, `/redoc`, `/openapi.json`) est désactivé en production.
- **Authentification RBAC par clé Bearer (`hmac.compare_digest`)** : `DA_API_KEY` protège `/chat`, `GET /documents` et `/chunks` ; `DA_ADMIN_API_KEY` protège l'écriture et la suppression (`POST /documents`, `DELETE /documents/{id}`).
- **Défenses HTTP (OWASP)** : en-têtes `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Content-Security-Policy` (`sandbox` pour les fichiers servis, `default-src 'none'` pour les routes JSON), `X-Request-ID` assaini, limite de taille HTTP chunked-safe (`413`), protection CSRF par `Origin` (`403`), limite de débit par IP (`429`) et sémaphore de concurrence sur `/chat` (`503`).
- **Protection SSRF** : validation stricte de `DA_OLLAMA_URL` et `DA_LLM_BASE_URL` (schéma HTTP/HTTPS, refus des identifiants dans l'URL, refus des plages link-local/métadonnées `169.254.169.254`, multicast, `0.0.0.0` et RFC1918 sauf `DA_ALLOW_PRIVATE_UPSTREAM=true`, `follow_redirects=False`).
- **Défenses documentaires & LLM** : fichiers HTML servis en `text/plain` en bac à sable, anti-bombe DOCX (taille décompressée <= 100 Mo, <= 20 000 paragraphes, <= 5 000 passages), délimitation des sources dans le prompt, masquage dès le flux des contacts hors sources ou hors `DA_TRUSTED_DOMAINS`, et compatibilité drop-in avec [LLM-Shield](https://github.com/mohamed-ali-akir/llm-shield) pour le filtrage prompt injection / PII / sortie.

## Déploiement recommandé en production

1. Définir `DA_ENV=production`, des clés distinctes `DA_API_KEY` et `DA_ADMIN_API_KEY`, et un mot de passe Postgres fort.
2. Placer un reverse proxy TLS (Caddy, Nginx, Traefik) devant le backend et le frontend.
3. Intercaler **LLM-Shield** via `DA_LLM_BASE_URL` + `DA_LLM_API_KEY` et configurer `DA_TRUSTED_DOMAINS`.
4. Restreindre `DA_CORS_ORIGINS` au domaine exact du frontend.

## Signaler une vulnérabilité

Si vous découvrez une faille de sécurité, merci de ne pas ouvrir d'issue publique : utilisez l'onglet **Security > Advisories** du dépôt GitHub pour un signalement privé.
