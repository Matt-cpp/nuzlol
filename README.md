# nuzlol

Tracker de runs **Nuzlocke pour League of Legends** : on applique les règles du Nuzlocke
Pokémon à LoL, en solo ou en équipe, avec les données de l'API Riot.

- Règles du jeu, architecture et feuille de route : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Mise en production** (Docker Compose, Cloudflare Tunnel, sauvegardes) : [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md)

## Démarrage rapide (production)

```sh
cp .env.example .env      # POSTGRES_PASSWORD, PUBLIC_URL, RIOT_API_KEY, Discord…
docker compose up -d --build
```

Le site écoute sur http://127.0.0.1:8080 ; branche-y Cloudflare Tunnel ou ton reverse proxy.
- Ruleset par défaut : [rulesets/default.yaml](rulesets/default.yaml)

## Développement

Prérequis : Python 3.12+ ; Docker pour PostgreSQL et Redis (à partir de l'étape 1b).

```sh
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows ; sous Linux/macOS : source .venv/bin/activate
pip install -e ".[dev]"

pytest                        # tests
ruff check src tests          # lint
ruff format src tests         # formatage
pyright                       # typage (strict)
```

Après avoir modifié la configuration d'une règle, régénérer le JSON Schema du ruleset :

```sh
python -m nuzlol.engine.schema ../rulesets/ruleset.schema.json
```

Infrastructure locale (PostgreSQL + Redis) et migrations :

```sh
cp .env.example .env
docker compose -f deploy/docker-compose.dev.yml up -d
cd backend
alembic upgrade head          # applique les migrations
alembic check                 # vérifie que les modèles et les migrations sont alignés
```

Les tests d'intégration (`tests/domain`) créent leur propre base `nuzlol_test` sur ce
PostgreSQL (`TEST_DATABASE_URL` pour en changer). Sans PostgreSQL, ils sont ignorés
(`REQUIRE_DB=1` les rend obligatoires, comme en CI).

Lancer l'API en local (documentation interactive sur http://localhost:8000/api/docs) :

```sh
cd backend
uvicorn nuzlol.api.app:app --reload
```

Lancer le worker (détection et ingestion des parties, nécessite `RIOT_API_KEY`) :

```sh
cd backend
python -m nuzlol.worker
```

Régénérer les fixtures de test à partir de vraies parties (anonymisées automatiquement) :

```sh
python scripts/fetch_fixtures.py                   # joueurs Challenger EUW
python scripts/fetch_fixtures.py --riot-id "Nom#TAG"
```

Lancer le front (http://localhost:5173, l'API doit tourner sur le port 8000) :

```sh
cd frontend
pnpm install
pnpm dev          # pnpm check / pnpm test / pnpm build
```

En développement, mettre `PUBLIC_URL=http://localhost:5173` dans `.env` : le front et l'API
partagent alors la même origine grâce au proxy de Vite.

Sans application Discord, mettre `DEV_LOGIN=true` dans `.env` pour se connecter avec
`POST /api/auth/dev-login`. Pour Discord : créer une application sur
https://discord.com/developers, ajouter l'URL de redirection
`<PUBLIC_URL>/api/auth/discord/callback` et renseigner `DISCORD_CLIENT_ID` /
`DISCORD_CLIENT_SECRET`.

## Organisation

```
backend/src/nuzlol/engine/   moteur de règles pur (aucune entrée/sortie)
  rules/                     une règle par fichier, découverte automatiquement
backend/src/nuzlol/db/       modèles SQLAlchemy
backend/src/nuzlol/domain/   services applicatifs (runs, comptes Riot, invitations)
backend/src/nuzlol/api/      API FastAPI (routes, contrôle d'accès, CSRF)
backend/src/nuzlol/auth/     Discord OAuth2 et sessions
backend/src/nuzlol/riot/     client Riot, rate limiter Redis, lecture des matchs, Data Dragon
backend/src/nuzlol/worker/   worker de fond (polling, ingestion, rattrapage)
backend/scripts/             outils (récupération des fixtures)
backend/migrations/          migrations Alembic
backend/tests/engine/        tests du moteur (unitaires et propriétés)
backend/tests/domain/        tests d'intégration PostgreSQL
backend/tests/api/           tests de l'API (dont autorisation), Riot et Discord simulés
backend/tests/riot/          client Riot, rate limiter (Redis réel), lecture de vraies parties
backend/tests/worker/        cycle complet du worker sur les fixtures
frontend/                    interface SvelteKit (SPA) : tableau de bord, roue, profil
rulesets/                    ruleset par défaut et son JSON Schema
compose.yaml                 déploiement de production (api, worker, web, db, redis, backup, tunnel)
deploy/                      Dockerfiles, Caddyfile, script de sauvegarde, compose de dev
docs/                        architecture et décisions
```
