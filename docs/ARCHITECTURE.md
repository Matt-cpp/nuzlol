# Architecture : Nuzlocke LoL

Document de référence : règles du jeu retenues, architecture, schéma de données, étapes.

## 1. Règles du jeu (décisions)

| Sujet | Règle | Paramètre du ruleset |
|---|---|---|
| Starter | Chaque membre reçoit N champions au hasard et en choisit un. En équipe, chacun a son propre roster. | `starter.pool_size` (3) |
| Type de partie | Imposé par le système. La partie valide de rang n est une capture si `n ≥ F` et `(n − F) % X == 0`. | `game_type.capture_every` (3), `game_type.first_capture_at` (null = X) |
| Compteur | N'avance qu'avec les parties valides : remakes, files non comptées et parties invalides ne comptent pas. Le type est figé à la détection. | |
| Compteur en équipe | Partagé : les parties détectées pendant que le compteur vaut c prennent toutes le rang c + 1. Les membres qui jouent ensemble sont en capture en même temps et tirent chacun leur roue. | `game_type.counter_scope` (`team` / `player`) |
| Drops | Tuer un champion donne une chance de le capturer. Les kills sur un même champion sont additionnés en fin de partie : un seul tirage par champion, avec une probabilité qui augmente avec les kills. Les drops sont aussi possibles en partie de capture. | `drops.chance_per_kill` (0,05), `drops.formula` (`linear` : p × kills / `compound` : 1 − (1 − p)^kills), `drops.max_chance`, `drops.in_capture_games` (true), `drops.max_per_game` |
| Roue | En fin de partie de capture, uniquement parmi les champions tués pendant la partie, pondérés par le nombre de kills. Sans kill, la roue ne tourne pas et on passe à la partie classique suivante. | `wheel.weighting` (`kills` / `uniform`) |
| Captures exclues | Champion déjà possédé (vivant ou mort), obtenu par drop dans la même partie, ou déclaré non possédé en jeu par le joueur. | `unowned.respect_list` (true) |
| Défaite | Le champion joué meurt. Les captures de la partie (drops et roue) sont annulées (règle classique) ou gardées. Ordre de résolution : captures, puis mort, puis fin de run. Si les captures sont gardées, une capture peut donc sauver une run. | `loss.keep_captures` (false) |
| Hors roster | Une partie jouée avec un champion hors roster ou mort est invalide et ne compte pas. Pénalité facultative : un champion vivant tiré au hasard meurt. | `off_roster.kill_random_champion` (false) |
| Files | Normal Draft (400), Ranked Solo/Duo (420), Ranked Flex (440). Swiftplay et Quickplay ne sont pas comptées. | `queues.allowed` |
| Fin de run | Un membre sans champion vivant est éliminé. La run se termine quand tous les membres le sont. « Relancer » (owner) crée une nouvelle run chaînée (`previous_run_id`, unique) avec les mêmes membres et le même ruleset figé : retour au choix du starter, compteur à zéro. | |
| Plusieurs runs | Une partie compte pour une seule run : la « run active » que le joueur choisit en arrivant sur le site. Elle est figée à la détection. | |
| Comptes Riot | Tous sur EUW. Un utilisateur peut lier plusieurs comptes vérifiés, et toutes ses parties comptent pour sa run active. | |
| Équipe | Chaque membre a son roster. La run d'équipe permet de suivre ensemble les rosters, cimetières et parties de tous les membres. | |

Cas limite connu : si un joueur relance une partie avant que la précédente soit traitée (match-v5 a quelques minutes de délai), la précédente est supposée valide pour calculer le rang de la nouvelle.

## 2. Moteur de règles (`backend/src/nuzlol/engine`)

Le moteur est **pur** : aucune entrée/sortie, aucune horloge.

```python
process(state: RunState, event: Event, ruleset: Ruleset, rng: Rng) -> Outcome(state, effects)
replay(initial, events, ruleset, rng) -> (state, outcomes)
```

- **Événements** (`events.py`) : `run_started`, `member_joined`, `starter_chosen`, `unowned_list_updated`, `game_detected`, `game_finished` (résultat + kills par champion), `game_cancelled`.
- **Effets** (`effects.py`) : `starter_offered`, `champion_acquired`, `champion_died`, `game_type_determined`, `off_roster_warning`, `game_counted`, `penalty_applied`, `captures_cancelled`, `wheel_spun`, `wheel_skipped`, `game_recorded`, `member_eliminated`, `run_ended`, `draw_made`. Chaque effet sait se réappliquer sur l'état.
- **Règles** (`rules/`) : un fichier par règle. Il déclare sa section de configuration (modèle pydantic avec ses valeurs par défaut) et ses handlers `@on(Evenement, Phase.X)`. Les règles sont découvertes automatiquement : **ajouter une règle revient à ajouter un fichier**. Le ruleset, son JSON Schema (donc l'éditeur du front) et le pipeline suivent sans autre modification.
- **Phases** : VALIDATE → ASSIGN → CHECK → COUNT → CAPTURE → DEATH → RECORD → END. Une partie écartée (remake, hors roster…) saute les phases restantes, sauf RECORD et END.
- **Erreurs** : `RuleViolation` (commande refusée, rien n'est appliqué) et `AlreadyProcessed` (match déjà appliqué, base de l'idempotence).
- **Hasard** (`rng.py`) : `HMAC-SHA256(graine, contexte)`, avec un contexte stable comme `drop:EUW1_123:membre:157`. Le rejeu est déterministe. Commit-reveal : `sha256(graine)` est publié au lancement et la graine révélée en fin de run. `verify.py` recalcule n'importe quel tirage.
- **Ruleset** : `rulesets/default.yaml`, validé par pydantic et figé dans la run au lancement. `rulesets/ruleset.schema.json` est généré par `python -m nuzlol.engine.schema`.

## 3. Architecture applicative

```
Cloudflare Tunnel / Caddy ── /     → front (SvelteKit SPA, fichiers statiques)
                          └─ /api  → api (FastAPI) ── SSE /api/runs/{id}/live
api ─┬─ PostgreSQL (source de vérité : run_events + projections)
     └─ Redis (rate limiter partagé, cache, pub/sub temps réel) ─┬─ worker (asyncio)
                                                                 └─ api
```

- **Service `domain.runs.RunService`** : seul point d'écriture d'une run. Dans **une transaction** qui verrouille la ligne `runs` (`SELECT … FOR UPDATE`), il charge l'instantané `runs.state`, appelle `process`, ajoute l'événement à `run_events`, puis met à jour l'instantané et les projections (`run_effects`, `roster_entries`, `run_games`, `run_members.eliminated`, statut de la run). Les effets sont diffusés après le commit (`EffectPublisher`, branché sur Redis à l'étape 4). Un `RuleViolation` annule tout.
- **Correction manuelle** : `preview_correction` montre les conséquences (rosters avant/après, statut, événements devenus invalides) sans rien écrire. `correct` ajoute une ligne à `run_event_corrections` (auteur, raison obligatoire ; `payload` nul annule l'événement), puis rejoue tout le journal et réécrit les projections. `run_events` n'est jamais modifié. Seuls les événements de partie sont corrigeables, en gardant le même match.
- **Tirages** : les effets `draw_made` sont stockés dans `run_effects` ; pas de table dédiée.
- **Évolution du ruleset** : une run garde son ruleset figé, mais une section ajoutée plus tard prend ses valeurs par défaut au chargement. Une nouvelle règle doit donc avoir des valeurs par défaut neutres (qui ne changent rien aux runs existantes).
- **Worker** : planificateur adaptatif (sorted set Redis `next_poll_at`) et file d'ingestion dans Postgres (`ingest_jobs`, contrainte unique). Spectator sert à détecter le statut en direct et à figer le type. Match-v5 et sa timeline donnent le résultat et les kills (`CHAMPION_KILL`, `killerId` → participant → `championId`). Une réconciliation périodique via `match-v5 /ids` rattrape les parties manquées.
- **Rate limiter** : token bucket dans Redis (Lua), par route (`euw1` / `europe`) et par méthode, synchronisé sur les headers `X-*-Rate-Limit(-Count)`. Les 429 sont gérés avec `Retry-After`. Priorités : interactif > ingestion > polling.
- **Auth** : Discord OAuth2, sessions côté serveur (cookie HttpOnly, SameSite=Lax), vérification de l'Origin sur les requêtes qui modifient des données. Liaison Riot : icône de base à mettre dans les 15 minutes, vérifiée via summoner-v4. Un PUUID n'appartient qu'à un seul utilisateur, avec transfert si quelqu'un d'autre prouve qu'il possède le compte.
- **Autorisation** : `require_member` / `require_owner` sur chaque route `/runs/{id}` et sur le flux SSE. Un non-membre reçoit 404. Un méta-test vérifie que chaque route est protégée.

### Worker (`backend/src/nuzlol/worker`, lancé par `python -m nuzlol.worker`)

- **Comptes suivis** : comptes Riot vérifiés des joueurs dont la run active est en cours et qui ne sont pas éliminés (liste rafraîchie chaque minute).
- **Polling spectator adaptatif** : 60 s en partie, 45 s dans les 15 min qui suivent une partie, 180 s sinon.
- **Détection** : `live_games` garde la run ciblée, figée à la détection. Le moteur reçoit `game_detected`, qui fige le type de partie et lève l'alerte « hors roster ». Si spectator masque le joueur (PUUID absent), la partie est suivie quand même (champion inconnu) pour voir sa fin ; son type est alors déterminé à l'ingestion.
- **Fin de partie** : un job `ingest_jobs` est créé (unique par PUUID + match), traité 15 s plus tard (mesuré : match-v5 publie le match dès que spectator ne voit plus la partie). L'ingestion récupère le match et la timeline, mis en cache dans `riot_cache` sans les `participantFrames`. Elle en déduit le résultat et les kills (`CHAMPION_KILL` → `killerId` → `victimId` → champion), puis soumet `game_finished`.
- **Rattrapage** toutes les 10 min (`match-v5 /ids` depuis le début de la run) : les parties manquées sont traitées dans l'ordre chronologique. Les parties antérieures au lancement de la run sont ignorées.
- **Match pas encore publié** : nouvelles tentatives espacées de 1 à 15 min. Après environ 2 h 30, le job échoue et la partie est annulée (`game_cancelled`).
- **Synchronisation manuelle** (bouton « Synchroniser » d'une run, `POST /api/runs/{id}/sync`) : pour chaque compte suivi de la run, interrogation spectator, rattrapage, puis traitement immédiat des jobs en attente, en priorité interactive. Un match pas encore publié reste en attente sans consommer les tentatives du worker. Une synchronisation par run toutes les 15 s au plus.
- **Robustesse** : une erreur sur un compte n'interrompt pas le suivi des autres ; un job interrompu par une erreur inattendue est remis en attente au lieu de rester « en cours ».
- **Clé refusée** (401/403) : le worker se met en pause 5 min, le job reste en attente et rien n'est perdu. Les jobs interrompus par un arrêt brutal repartent au démarrage.
- **Match refusé** (403 alors que la clé marche) : Riot refuse de servir certains matchs précis. Après un 403, un appel témoin (`status-v4`) départage : s'il passe, seul le match est en cause, le job échoue aussitôt et la partie est annulée, sans pause du worker ni message « clé invalide ».
- **Data Dragon** : vérifié toutes les 6 h, la table `champions` (noms en français) n'est mise à jour qu'à un nouveau patch.
- **Fixtures** : vraies parties EUW anonymisées (`scripts/fetch_fixtures.py`). Les tests recoupent les kills reconstitués depuis la timeline avec les statistiques officielles des 10 joueurs.

### Temps réel (`backend/src/nuzlol/realtime.py`)

- L'API (`RunService`) et le worker publient après chaque commit sur le canal Redis `run:<id>` : `effects` (avec le `seq` et les effets), `rebuilt` (après une correction) et `presence` (début ou fin de partie).
- `GET /api/runs/{id}/live` est un flux SSE réservé aux membres. Un battement de cœur part toutes les 20 s (compatible Cloudflare), et les droits sont revérifiés à chaque battement. La session PostgreSQL de la requête est rendue avant le streaming (`Depends(scope="function")`).
- Le client recharge ce qui a changé (vue de la run, effets depuis le dernier `seq`) : un message perdu ne désynchronise rien, et une reconnexion recharge tout.
- **Roue** : le résultat vient de l'effet `wheel_spun` (candidats, poids, résultat). L'animation ne fait que l'afficher. Le rafraîchissement de la page est différé jusqu'à la fin de l'animation, pour ne pas révéler le résultat.

### Front (`frontend/`, SvelteKit 3 en SPA, Svelte 5)

Pages : accueil (`static/index.html`, page statique servie sur `/` : présentation et connexion Discord ; un joueur déjà connecté est envoyé sur `/app`), `/app` (choix de la run active à l'arrivée s'il y en a plusieurs, connexion de développement), mes runs, tableau de bord d'une run (avec statistiques), corrections (owner), invitation, mes règles et éditeur, profil (comptes Riot, records, champions non possédés). L'éditeur de règles est généré depuis le JSON Schema : une règle ajoutée côté serveur y apparaît sans toucher au front. Le front est servi en fichiers statiques sur la même origine que l'API (proxy Vite en développement, reverse proxy en production). Les autres routes retombent sur le fallback de la SPA (`200.html`). La page d'accueil charge le kit du skill design-taste-frontend (`static/assets/` : système, mouvements, effet de fond, diagramme, icônes) ; l'application en reprend les jetons dans `src/app.css` (palette, Outfit et DM Mono, rayons, boutons).

### API (`backend/src/nuzlol/api`)

Documentation interactive : `/api/docs`. Erreurs toujours au format `{"error": {"code", "message"}}`.

| Route | Accès | Rôle |
|---|---|---|
| `GET /api/auth/discord/login`, `/callback` | public | OAuth2 Discord (`state` en cookie, puis session) |
| `POST /api/auth/dev-login` | `DEV_LOGIN=true` seulement | connexion sans Discord en local |
| `POST /api/auth/logout` | connecté | révoque la session |
| `GET /api/me`, `PUT /api/me/unowned`, `PUT /api/me/active-run` | connecté | profil, champions non possédés, run active |
| `POST /api/riot-accounts/verifications`, `…/{id}/check`, `DELETE /api/riot-accounts/{id}` | connecté | liaison Riot par icône |
| `GET/POST /api/runs` | connecté | mes runs, création (ruleset par défaut ou personnalisé, validé puis figé) |
| `GET /api/runs/{id}`, `/games`, `/feed`, `/events`, `/live` (SSE), `POST …/starter` | membre | vue de la run, historique, effets, journal, choix du starter |
| `GET /api/runs/{id}/stats` | membre | par joueur et par champion : parties, V/D, kills, captures, durée de vie |
| `POST …/start`, `…/invites`, `…/manual-games`, `…/corrections(/preview)`, `…/restart` | owner | lancement, invitations, saisie manuelle, corrections, relance |
| `GET/POST /api/rulesets`, `GET/PUT/DELETE /api/rulesets/{id}` | connecté (les siens) | rulesets enregistrés, privés ; une run en garde une copie figée |
| `GET /api/me/records` | connecté | historique des runs, records, champions les plus joués |
| `GET /api/invites/{code}`, `POST …/join` | connecté | aperçu et adhésion |
| `GET /api/health`, `/champions`, `/rulesets/default`, `/rulesets/schema` | public | divers (le schéma sert à générer l'éditeur de règles) |

Sécurité : les requêtes qui modifient des données doivent porter `Origin` = `PUBLIC_URL` (CSRF). Les cookies sont `HttpOnly; SameSite=Lax` (et `Secure` en HTTPS). Les tests d'autorisation découvrent automatiquement toutes les routes `{run_id}` : garde obligatoire, 404 pour un non-membre, 401 pour un anonyme, 403 pour un membre sur une route d'owner.

## 4. Schéma de données (`backend/src/nuzlol/db/models.py`, migration `0001`)

| Table | Colonnes clés |
|---|---|
| `users` | id, discord_id (unique), display_name, avatar, active_run_id, unowned_champions int[] |
| `sessions` | id_hash, user_id, expires_at |
| `riot_accounts` | id, user_id, puuid (unique), game_name, tag_line, platform, profile_icon_id, summoner_level, verified_at |
| `riot_verifications` | user_id, puuid, expected_icon_id, expires_at, status |
| `champions` | key (pk), slug, name, image, ddragon_version |
| `rulesets` | id, owner_id (null = système), name, parent_id, schema_version, config jsonb |
| `runs` | id, name, kind, status, ruleset_snapshot jsonb, ruleset_source_id, seed, seed_commitment, previous_run_id, dates |
| `run_members` | run_id, user_id, role (owner/member), joined_at |
| `run_invites` | code_hash, run_id, expires_at, max_uses, uses |
| `run_events` | id, run_id, seq (unique par run), type, payload jsonb, actor_user_id, reason, occurred_at, recorded_at |
| `run_event_corrections` | id, run_id, target_seq, payload jsonb (nul = annulé), actor_user_id, reason |
| `run_effects` | run_id, event_seq, idx, type, payload jsonb (journal des effets : historique, temps réel) |
| `roster_entries` | projection : run_id, member_id, champion_key, status, source, acquired/died match, dates |
| `run_games` | projection : run_id, member_id, match_id, champion, game_type, ordinal, status, win, kills jsonb ; unique(run_id, member_id, match_id) |
| `live_games` | riot_account_id, match_id, champion, queue_id, detected_at, run_id |
| `ingest_jobs` | puuid, match_id (unique ensemble), status, attempts, next_attempt_at, last_error |
| `riot_cache` | key, payload jsonb, fetched_at (immuable pour les matchs terminés) |

## 5. Étapes

| # | Contenu | État |
|---|---|---|
| 0 | Squelette, CI, compose de dev | fait |
| 1a | Moteur de règles, ruleset par défaut et schéma, RNG vérifiable, tests | fait |
| 1b | Modèles SQLAlchemy, migration Alembic, service `domain` (transaction, verrou, projections, rejeu, corrections) | fait |
| 2 | Auth Discord, client Riot et rate limiter, liaison de compte, API des runs, invitations, saisie manuelle et corrections, tests d'autorisation | fait (backend ; le front arrive avec l'étape 4) |
| 3 | Worker : spectator, ingestion match/timeline, rattrapage, Data Dragon (corrections manuelles : faites à l'étape 2) | fait |
| 4 | Tableau de bord, SSE, roue animée, historique, profil (liaison Riot, champions non possédés), invitations | fait |
| 5 | Éditeur de rulesets (formulaire généré depuis le JSON Schema), stats par champion, records, page de corrections et saisie manuelle, relance d'une run terminée | fait |
| 6 | Images Docker de prod, Caddy, Cloudflare Tunnel, sauvegardes, documentation ([DEPLOIEMENT.md](DEPLOIEMENT.md)) | fait |
