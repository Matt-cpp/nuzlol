# Pause par joueur + parties hors roster — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** un joueur met sa participation à une run en pause (ses parties ne comptent plus) puis
reprend ; une partie hors roster en cours ne fait plus avancer le compte à rebours de capture.

**Architecture :** les périodes de pause sont stockées dans une table `member_pauses`, hors du
moteur. Le tracker (worker) écarte, avant le moteur, toute partie dont l'heure de début tombe
dans une pause : à la détection (`poll`) et à l'ingestion (`ingest`, qui couvre aussi le
rattrapage et la synchronisation manuelle). Côté moteur, `next_ordinal` ignore les parties en
attente jouées avec un champion qui n'est pas vivant.

**Tech Stack :** Python 3 / FastAPI / SQLAlchemy async / Alembic / PostgreSQL ; SvelteKit 5.

**Spec :** `docs/superpowers/specs/2026-12-14-pause-joueur-design.md`

## Global Constraints

- Textes d'interface et docstrings en français ; identifiants en anglais (convention du dépôt).
- Pause par joueur, déclenchée uniquement par le joueur lui-même (`MemberDep`, pas `OwnerDep`).
- Pas de pause automatique à la fermeture du site.
- Une partie compte si elle a **commencé** hors pause (heure de début du match).
- Pause possible seulement si la run est `active` et le membre non éliminé.
- Une seule pause ouverte (`ended_at IS NULL`) par (run, joueur).
- CI à garder verte : `ruff check src tests`, `ruff format --check src tests`, `pyright`,
  `pytest`, `alembic upgrade head && alembic check` (backend) ; `pnpm check`, `pnpm test`,
  `pnpm build` (frontend).

## Review Focus

1. Partie commencée pendant la pause et toujours en cours après « Reprendre » : ne doit pas
   compter (ni détectée par `poll`, ni comptée à l'ingestion). → Task 3, `test_game_started_during_pause_still_running_after_resume_is_not_detected`.
2. Partie déjà détectée (en attente dans le moteur) dont le début tombe finalement dans une
   pause : elle doit être annulée, pas laissée en attente pour toujours (sinon elle fausse le
   rang des parties suivantes). → Task 3, `test_pending_game_found_inside_a_pause_is_cancelled`.
3. Partie lancée avant la pause, finie pendant : compte normalement. → Task 3,
   `test_game_started_before_the_pause_counts`.
4. Double clic sur « Mettre en pause » : une seule pause ouverte, la seconde requête reçoit
   `409 already_paused` (et l'index unique partiel protège contre la course). → Task 2 et 4.
5. Partie hors roster en cours, puis partie valide détectée avant le traitement de la
   première : la partie valide prend le rang attendu, pas le suivant. → Task 1,
   `test_off_roster_pending_game_does_not_take_a_rank`.

---

### Task 1 : une partie hors roster en attente ne prend pas de rang

**Files :**
- Modify : `backend/src/nuzlol/engine/rules/game_type.py` (`next_ordinal`)
- Test : `backend/tests/engine/test_game_type.py`

**Interfaces :**
- Produces : `next_ordinal(cfg, state, member) -> int` (signature inchangée) ; comportement :
  les parties de `member.pending` dont `member.is_alive(p.champion)` est faux sont ignorées
  dans le calcul de `own_pending`.

- [ ] **Step 1 : écrire les tests qui échouent** (dans `test_game_type.py`, harnais `Harness`
  comme les tests voisins ; `solo()` = run solo, `capture_every=3` par défaut ; champion 33
  hors roster)

```python
def test_off_roster_game_in_progress_does_not_move_the_countdown() -> None:
    h = solo()
    before = next_game(h.state, h.ruleset, "alice")
    h.detect("alice", 33)  # hors roster, en attente
    after = next_game(h.state, h.ruleset, "alice")
    assert (after.ordinal, after.games_until_capture) == (before.ordinal, before.games_until_capture)


def test_off_roster_pending_game_does_not_take_a_rank() -> None:
    h = solo()
    off_id, _ = h.detect("alice", 33)
    _, detected = h.detect("alice", h.starter())  # relancée avant le traitement de la 1re
    assert one(detected, GameTypeDetermined).ordinal == 1
```

  (Adapter `solo()` / accès au ruleset aux helpers réellement présents dans le fichier ou le
  harnais ; les assertions restent celles-ci.)

- [ ] **Step 2 : lancer les tests, vérifier l'échec**

  Run : `cd backend && pytest tests/engine/test_game_type.py -k off_roster -v`
  Expected : FAIL (ordinal 2 au lieu de 1 ; compte à rebours décalé de 1).

- [ ] **Step 3 : modifier `next_ordinal`** : filtrer `member.pending.values()` sur
  `member.is_alive(p.champion)`. Mettre à jour sa docstring (« une partie en attente jouée
  avec un champion hors roster ou mort sera invalide : elle ne prend pas de rang »).

- [ ] **Step 4 : lancer tous les tests du moteur**

  Run : `cd backend && pytest tests/engine -v`
  Expected : PASS (y compris `test_replay.py`).

- [ ] **Step 5 : commit**

```bash
git add backend/src/nuzlol/engine/rules/game_type.py backend/tests/engine/test_game_type.py
git commit -m "Une partie hors roster en cours ne fait plus avancer le compteur de capture"
```

---

### Task 2 : périodes de pause (modèle, migration, domaine)

**Files :**
- Modify : `backend/src/nuzlol/db/models.py` (nouveau modèle `MemberPause`, section Runs)
- Create : `backend/migrations/versions/0003_member_pauses.py`
- Create : `backend/src/nuzlol/domain/pauses.py`
- Test : `backend/tests/domain/test_pauses.py`

**Interfaces :**
- Produces (modèle) : `MemberPause` — table `member_pauses` : `id: int` (PK auto),
  `run_id: uuid` (FK `runs.id` ON DELETE CASCADE), `user_id: uuid` (FK `users.id` ON DELETE
  CASCADE), `started_at: datetime`, `ended_at: datetime | None`. Index `(run_id, user_id)` et
  index unique partiel `uq_member_pauses_open` sur `(run_id, user_id)` `WHERE ended_at IS NULL`.
- Produces (domaine, `nuzlol.domain.pauses`) :
  - `class PauseError(Exception)` avec attributs `code: str`, `message: str` ; codes :
    `run_inactive`, `member_eliminated`, `already_paused`, `not_paused`.
  - `async def pause(session: AsyncSession, run: Run, user_id: uuid.UUID, now: datetime) -> None`
    — vérifie `run.status is RunStatus.ACTIVE`, membre non éliminé (`RunMember.eliminated`),
    aucune pause ouverte ; ajoute la ligne. Ne commit pas.
  - `async def resume(session: AsyncSession, run: Run, user_id: uuid.UUID, now: datetime) -> None`
    — ferme la pause ouverte (`ended_at = now`) ; `not_paused` s'il n'y en a pas. Ne commit pas.
  - `async def paused_at(session: AsyncSession, run_id: uuid.UUID, user_id: uuid.UUID, at: datetime) -> bool`
    — vrai si une pause vérifie `started_at <= at` et (`ended_at IS NULL` ou `at < ended_at`).
  - `async def open_pauses(session: AsyncSession, run_id: uuid.UUID) -> dict[uuid.UUID, datetime]`
    — `user_id → started_at` des pauses ouvertes de la run.

- [ ] **Step 1 : écrire les tests qui échouent** (`tests/domain/test_pauses.py`, fixtures
  `sessions`, `service`, `make_user` de `tests/conftest.py` ; run solo démarrée avec starter
  comme dans `tests/worker/test_tracker.py::setup_player`, sans compte Riot)

  - `test_pause_then_resume_defines_a_closed_interval` : pause à `t0`, resume à `t0+1h` →
    `paused_at(t0)` vrai, `paused_at(t0+30min)` vrai, `paused_at(t0+1h)` faux,
    `paused_at(t0-1s)` faux ; `open_pauses` vide après resume, `{user: t0}` avant.
  - `test_open_pause_covers_everything_after_its_start` : pause à `t0` sans resume →
    `paused_at(t0+10 days)` vrai.
  - `test_cannot_pause_twice` : 2e `pause` → `PauseError` code `already_paused`.
  - `test_cannot_resume_without_pause` → code `not_paused`.
  - `test_pause_requires_an_active_run` : run en lobby (`service.create_run` sans start) →
    code `run_inactive`.
  - `test_eliminated_member_cannot_pause` : `RunMember.eliminated = True` → code
    `member_eliminated`.
  - `test_pauses_are_per_player` : run équipe à deux, alice en pause → `paused_at` faux pour bob.

- [ ] **Step 2 : lancer, vérifier l'échec**

  Run : `cd backend && pytest tests/domain/test_pauses.py -v`
  Expected : FAIL (`ModuleNotFoundError: nuzlol.domain.pauses`).

- [ ] **Step 3 : ajouter le modèle `MemberPause`** dans `models.py` (après `RunMember`).

- [ ] **Step 4 : générer la migration** avec la base locale à jour :
  `cd backend && alembic upgrade head && alembic revision --autogenerate -m "pauses des joueurs" --rev-id 0003`,
  renommer le fichier en `0003_member_pauses.py`, vérifier `down_revision = "0002"`, l'index
  partiel (`postgresql_where`) et un `downgrade` qui supprime la table. Docstring en français
  comme `0002`.

- [ ] **Step 5 : implémenter `domain/pauses.py`** (interfaces ci-dessus).

- [ ] **Step 6 : lancer les tests + vérif migration**

  Run : `cd backend && pytest tests/domain -v && alembic upgrade head && alembic check`
  Expected : PASS ; `alembic check` : « No new upgrade operations detected ».

- [ ] **Step 7 : commit**

```bash
git add backend/src/nuzlol/db/models.py backend/migrations/versions/0003_member_pauses.py backend/src/nuzlol/domain/pauses.py backend/tests/domain/test_pauses.py
git commit -m "Périodes de pause des joueurs (modèle, migration, domaine)"
```

---

### Task 3 : le tracker écarte les parties commencées en pause

**Files :**
- Modify : `backend/src/nuzlol/worker/tracker.py` (`poll`, `_ingest`, docstring du module)
- Test : `backend/tests/worker/test_tracker.py`

**Interfaces :**
- Consumes : `paused_at(session, run_id, user_id, at) -> bool` (Task 2) ; `pause` / `resume`
  pour mettre en place les tests.
- Produces : raison de job `"paused"` dans `IngestJob.last_error` ; `GameCancelled(reason="paused")`.

Règles :
- `poll` : pour une partie **nouvelle** (`existing is None`), calculer son début
  `started = datetime.fromtimestamp(game.game_start_time / 1000, UTC)` si
  `game.game_start_time > 0`, sinon `now`. Si `paused_at(session, account.run_id,
  account.user_id, started)` : ne pas créer de `LiveGame` ni de `GameDetected` (la valeur
  renvoyée reste `game is not None`). Les parties déjà suivies continuent normalement.
- `_ingest` : juste après le test `before_run`, si `paused_at(..., run.id, user_id,
  game.started_at)` : si `match_id` est dans `state.members[str(user_id)].pending`
  (`self._runs.load`), soumettre `GameCancelled(member_id, match_id, reason="paused")`
  (ignorer `RuleViolation`) ; puis `_finish(job_id, IngestStatus.DONE, "paused")`, retour `True`.

- [ ] **Step 1 : écrire les tests qui échouent** (helpers existants : `setup_player`,
  `mock_live`, `mock_offline`, `mock_match`, `mock_history`, `rows` ; début de la partie de la
  fixture : `start = parse_player_game(fx.match(k), fx.timeline(k), fx.player(k)).started_at`)

  - `test_game_started_during_a_pause_is_not_counted` : pause de `start - 1 min` à
    `start + 2 h`, `reconcile` + `process_due` → aucune `RunGame`, job `DONE` avec
    `last_error == "paused"`.
  - `test_game_started_before_the_pause_counts` : pause ouverte à `start + 1 min` →
    `RunGame` `valid`.
  - `test_new_game_is_not_detected_while_paused` : pause ouverte à `utcnow() - 1 min`,
    `mock_live` (sans `gameStartTime` → début = maintenant) → `poll` renvoie `True`, aucune
    `LiveGame`, aucun nouvel `RunEvent`.
  - `test_game_started_during_pause_still_running_after_resume_is_not_detected` : `mock_live`
    avec `gameStartTime` = `start` en ms (ajouter un paramètre optionnel `start_ms` à
    `mock_live`), pause de `start - 1 min` à `start + 1 min` (fermée) → `poll` ne crée ni
    `LiveGame` ni `RunEvent`.
  - `test_pending_game_found_inside_a_pause_is_cancelled` : `poll` détecte la partie (pas de
    pause), puis insérer une pause fermée couvrant `start`, `mock_offline` + `mock_match`,
    `poll` + `process_due` → `RunGame` `status == "cancelled"`, `reason == "paused"`, et plus
    rien dans `state.members[...].pending`.

- [ ] **Step 2 : lancer, vérifier l'échec**

  Run : `cd backend && pytest tests/worker/test_tracker.py -k "pause or paused" -v`
  Expected : FAIL (la partie est comptée / détectée).

- [ ] **Step 3 : implémenter** les règles ci-dessus dans `poll` et `_ingest` ; ajouter une
  puce « pause » à la docstring du module.

- [ ] **Step 4 : lancer tous les tests worker + API sync**

  Run : `cd backend && pytest tests/worker tests/api/test_sync.py -v`
  Expected : PASS.

- [ ] **Step 5 : commit**

```bash
git add backend/src/nuzlol/worker/tracker.py backend/tests/worker/test_tracker.py
git commit -m "Le suivi des parties ignore les parties commencées pendant une pause"
```

---

### Task 4 : API pause / reprise et statut dans la vue de la run

**Files :**
- Modify : `backend/src/nuzlol/api/routes/runs.py` (2 routes)
- Modify : `backend/src/nuzlol/api/schemas.py` (`MemberView.paused_since`)
- Modify : `backend/src/nuzlol/api/views.py` (`run_view`)
- Test : `backend/tests/api/test_pause.py`

**Interfaces :**
- Consumes : `pause`, `resume`, `open_pauses`, `PauseError` (Task 2) ;
  `RedisPublisher.presence(run_id)` (existant, déclenche le rechargement de la vue côté client).
- Produces :
  - `POST /api/runs/{run_id}/pause` et `POST /api/runs/{run_id}/resume` (`MemberDep`) →
    `200` + `RunView` à jour. `PauseError` → `ApiError(409, exc.code, exc.message)`.
    Après commit, si `container.redis` n'est pas `None` : `RedisPublisher(container.redis).presence(run_id)`.
  - `MemberView.paused_since: datetime | None = Field(description="Début de la pause en cours")`,
    rempli depuis `open_pauses` dans `run_view`.

Messages d'erreur (français) :
- `run_inactive` : « La pause n'est possible que pendant une run en cours »
- `member_eliminated` : « Un joueur éliminé ne peut pas se mettre en pause »
- `already_paused` : « Tu es déjà en pause »
- `not_paused` : « Tu n'es pas en pause »

- [ ] **Step 1 : écrire les tests qui échouent** (`tests/api/test_pause.py`, fixtures
  `login`, `champions`, helpers `started_solo`, `create_run`, `user_id` comme dans
  `test_sync.py`)

  - `test_member_pauses_and_resumes` : `POST pause` → 200, son membre a `paused_since` non
    nul ; 2e `POST pause` → 409 `already_paused` ; `POST resume` → 200, `paused_since` nul ;
    2e `resume` → 409 `not_paused`.
  - `test_pause_requires_a_started_run` : run créée non lancée → 409 `run_inactive`.
  - `test_pause_is_visible_to_teammates_and_only_mine` : run équipe (flux d'invitation de
    `test_invitation_flow`), bob se met en pause → `GET /api/runs/{id}` vu par alice : bob a
    `paused_since`, alice non.
  - `test_non_member_cannot_pause` : un tiers → 403/404 (même code que les autres routes
    `MemberDep`, cf. `test_authorization.py`).

- [ ] **Step 2 : lancer, vérifier l'échec**

  Run : `cd backend && pytest tests/api/test_pause.py -v`
  Expected : FAIL (404 sur la route).

- [ ] **Step 3 : implémenter** schéma, vue, routes (commit de session dans la route, puis
  `session.refresh(membership.run)` et `run_view`, comme `choose_starter`).

- [ ] **Step 4 : suite backend complète**

  Run : `cd backend && ruff check src tests && ruff format --check src tests && pyright && pytest`
  Expected : tout PASS, 0 erreur pyright.

- [ ] **Step 5 : commit**

```bash
git add backend/src/nuzlol/api backend/tests/api/test_pause.py
git commit -m "API : mise en pause et reprise d'un joueur dans sa run"
```

---

### Task 5 : interface — bouton, badge, rappel

**Files :**
- Modify : `frontend/src/lib/types.ts` (`Member.paused_since: string | null`)
- Modify : `frontend/src/lib/components/MemberCard.svelte` (badge)
- Modify : `frontend/src/routes/runs/[id]/+page.svelte` (bouton + rappel)

**Interfaces :**
- Consumes : `POST /runs/{id}/pause`, `POST /runs/{id}/resume` (Task 4) via `api.post<Run>` ;
  l'événement SSE `presence` (déjà écouté) recharge la vue pour les autres membres.

Comportement :
- `MemberCard` : si non éliminé et `member.paused_since`, afficher
  `<span class="status warning">En pause</span>` à la place de « En partie » / « Pas en partie ».
- Page de la run, zone `.actions`, à côté de « Synchroniser les parties », visible si
  `run.status === 'active' && myMember && !myMember.eliminated` : bouton « Mettre en pause »
  ou « Reprendre » (selon `myMember.paused_since`), via `act(...)` existant, toasts de succès
  « Pause activée : tes parties ne comptent plus » / « Pause terminée : tes parties comptent
  à nouveau » ; remplacer `run` par la réponse.
- Rappel : si `myMember?.paused_since` et run active, un `callout warning` sous l'en-tête :
  « **Tu es en pause** depuis {date(paused_since)} : les parties que tu lances ne comptent pas
  pour cette run. » + bouton « Reprendre ».

- [ ] **Step 1 : implémenter** les trois fichiers.

- [ ] **Step 2 : vérifier**

  Run : `cd frontend && pnpm check && pnpm test && pnpm build`
  Expected : 0 erreur, tests PASS, build OK.

- [ ] **Step 3 : vérification visuelle** : lancer l'app (skill `run`), sur une run active :
  mettre en pause → badge et rappel visibles, bouton devient « Reprendre » ; reprendre →
  retour à l'état normal. Largeur 375 px : les boutons d'action ne débordent pas.

- [ ] **Step 4 : commit**

```bash
git add frontend/src/lib/types.ts frontend/src/lib/components/MemberCard.svelte "frontend/src/routes/runs/[id]/+page.svelte"
git commit -m "Interface : mettre sa run en pause et reprendre"
```
