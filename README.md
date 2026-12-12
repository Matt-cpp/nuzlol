# nuzlol

Tracker de runs **Nuzlocke pour League of Legends** : on applique les règles du Nuzlocke
Pokémon à LoL, en solo ou en équipe, avec les données de l'API Riot.

- Règles du jeu, architecture et feuille de route : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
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

Infrastructure locale :

```sh
cp .env.example .env
docker compose -f deploy/docker-compose.dev.yml up -d
```

## Organisation

```
backend/src/nuzlol/engine/   moteur de règles pur (aucune entrée/sortie)
  rules/                     une règle par fichier, découverte automatiquement
backend/tests/engine/        tests du moteur (unitaires et propriétés)
rulesets/                    ruleset par défaut et son JSON Schema
deploy/                      fichiers Docker Compose
docs/                        architecture et décisions
```
