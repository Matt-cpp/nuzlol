# Déploiement (auto-hébergement)

Tout tourne avec Docker Compose sur une seule machine. HTTPS et l'exposition sur Internet
passent par Cloudflare Tunnel (recommandé) ou par un reverse proxy existant.

```
Internet ──HTTPS──► Cloudflare ──tunnel──► web (Caddy :80) ─┬─ fichiers du front
                                                            └─ /api ──► api ──► db, redis
                                            worker ──► API Riot, Data Dragon ──► db, redis
```

| Service | Rôle |
|---|---|
| `db` | PostgreSQL 16 (volume `db-data`) |
| `redis` | rate limiter Riot partagé, pub/sub temps réel (rien à persister) |
| `migrate` | applique les migrations, puis s'arrête ; `api`, `worker` et `backup` l'attendent |
| `api` | FastAPI (uvicorn) |
| `worker` | détection des parties, ingestion des matchs, Data Dragon |
| `web` | Caddy : sert le front et relaie `/api` (SSE sans mise en tampon) |
| `backup` | `pg_dump` quotidien dans `./backups`, conservation 14 jours |
| `cloudflared` | Cloudflare Tunnel (optionnel, profil `tunnel`) |

## 1. Prérequis

- Docker et Docker Compose v2.
- Un nom de domaine géré par Cloudflare (pour le tunnel).
- Une **clé API Riot**. Pour un site privé entre amis, demande une *Personal API Key* sur
  https://developer.riotgames.com : elle n'expire pas, contrairement à la clé de
  développement qui expire toutes les 24 h. Elle a les mêmes quotas (20 requêtes/s,
  100 requêtes/2 min), soit environ quinze joueurs suivis en même temps.
- Une **application Discord** pour la connexion (https://discord.com/developers/applications) :
  - *OAuth2 → Redirects* : `https://<ton-domaine>/api/auth/discord/callback` ;
  - note le *Client ID* et le *Client Secret*.

## 2. Configuration

```sh
git clone <dépôt> nuzlol && cd nuzlol
cp .env.example .env
```

Dans `.env`, renseigne au minimum :

| Variable | Valeur |
|---|---|
| `POSTGRES_PASSWORD` | un mot de passe long et aléatoire (`openssl rand -hex 24`) |
| `PUBLIC_URL` | `https://<ton-domaine>` (sans `/` final) : sert au contrôle CSRF, aux cookies `Secure` et au retour Discord |
| `RIOT_API_KEY` | ta clé Riot |
| `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET` | ton application Discord |
| `ALLOWED_DISCORD_IDS` | facultatif : IDs Discord autorisés à créer un compte, séparés par des virgules (vide = ouvert à tous) |
| `TUNNEL_TOKEN` | si tu utilises le service `cloudflared` (étape 4) |

`DATABASE_URL`, `REDIS_URL` et `DEV_LOGIN` sont imposés par `compose.yaml` : la connexion
de développement n'est jamais active en production.

## 3. Démarrage

```sh
docker compose up -d --build
docker compose ps          # migrate « exited (0) », les autres « running » / « healthy »
```

Le site répond sur `http://127.0.0.1:8080` (seulement depuis la machine, voir `WEB_BIND`).
Au premier démarrage, le worker télécharge la liste des champions (quelques secondes).

## 4. Cloudflare Tunnel

**Option A : tunnel dans Docker (recommandée).**

1. Cloudflare Zero Trust → *Networks → Tunnels → Create a tunnel* (type *cloudflared*).
2. Copie le jeton dans `.env` (`TUNNEL_TOKEN=...`).
3. Ajoute un *Public hostname* : `<ton-domaine>` → service `HTTP` → URL `web:80`.
4. Lance le profil :

```sh
docker compose --profile tunnel up -d
```

**Option B : cloudflared déjà installé sur la machine.** Fais pointer le *Public hostname*
vers `http://localhost:8080`.

Le temps réel (SSE) passe par Cloudflare sans réglage : le serveur envoie un battement de
cœur toutes les 20 s, bien en deçà du délai d'inactivité de Cloudflare (100 s).

Avec un autre reverse proxy (Nginx, Traefik…), relaie tout vers `127.0.0.1:8080`. Pour le
SSE, désactive la mise en tampon (Nginx : `proxy_buffering off;` ; l'API envoie déjà
`X-Accel-Buffering: no`).

## 5. Mises à jour

```sh
git pull
docker compose up -d --build     # les migrations s'appliquent automatiquement
docker image prune -f
```

## 6. Sauvegardes et restauration

Les sauvegardes sont dans `./backups` (une par jour, conservées `BACKUP_KEEP_DAYS` jours).
Copie ce dossier ailleurs régulièrement (autre disque, stockage distant).

Sauvegarde immédiate :

```sh
docker compose exec backup sh -c 'pg_dump --format=custom --file=/backups/manuel.dump'
```

Restauration (remplace toutes les données) :

```sh
docker compose stop api worker
docker compose exec backup sh -c 'pg_restore --clean --if-exists -d nuzlol /backups/<fichier>.dump'
docker compose start api worker
```

## 7. Exploitation

```sh
docker compose logs -f worker    # détection et ingestion des parties
docker compose logs -f api
docker compose restart worker
```

| Symptôme | Cause probable |
|---|---|
| `Clé Riot refusée : pause de 300 s` dans les logs du worker | clé expirée (clé de dev : 24 h). Mets la nouvelle clé dans `.env` puis `docker compose up -d api worker`. Les parties en attente sont traitées ensuite, rien n'est perdu. |
| « Requête refusée (origine inconnue) » | `PUBLIC_URL` ne correspond pas exactement à l'adresse du site (schéma, domaine, port). |
| Connexion Discord qui échoue | l'URL de redirection Discord doit être `<PUBLIC_URL>/api/auth/discord/callback`. |
| Parties non détectées | le joueur doit avoir un compte Riot vérifié et une **run active** en cours ; l'owner peut saisir une partie manquée dans « Corrections ». |
| Pas de mise à jour en direct | vérifie que le proxy ne met pas les réponses `text/event-stream` en tampon. |

## Sécurité

- Seul `web` publie un port, et seulement sur `127.0.0.1` par défaut. La base et Redis ne
  sont jamais exposés.
- La clé Riot et les secrets Discord restent dans `.env`, lu uniquement par `api` et
  `worker`, jamais par le front.
- Les images tournent avec un utilisateur non privilégié (`api`, `worker`).
