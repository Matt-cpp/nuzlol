"""Modèles d'entrée et de sortie de l'API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.db.models import MemberRole
from nuzlol.engine import NextGameInfo, RunKind
from nuzlol.engine.state import PendingGame, RunStatus


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Utilisateur ----------------------------------------------------------------------------


class UserView(Out):
    id: uuid.UUID
    display_name: str
    avatar_url: str | None
    active_run_id: uuid.UUID | None
    unowned_champions: list[int]


class RiotAccountView(Out):
    id: uuid.UUID
    puuid: str
    game_name: str
    tag_line: str
    platform: str
    profile_icon_id: int | None
    summoner_level: int | None
    verified_at: datetime


class RunSummary(BaseModel):
    id: uuid.UUID
    name: str
    kind: RunKind
    status: RunStatus
    role: MemberRole
    member_count: int
    created_at: datetime
    ended_at: datetime | None
    is_active: bool


class MeView(BaseModel):
    user: UserView
    riot_accounts: list[RiotAccountView]
    runs: list[RunSummary]


class UnownedIn(BaseModel):
    champions: list[int] = Field(max_length=300)


class ActiveRunIn(BaseModel):
    run_id: uuid.UUID | None


class DevLoginIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)


# --- Comptes Riot ---------------------------------------------------------------------------


class VerificationIn(BaseModel):
    riot_id: str = Field(min_length=1, max_length=64, examples=["Faker#KR1"])


class VerificationView(Out):
    id: uuid.UUID
    game_name: str
    tag_line: str
    expected_icon_id: int
    expires_at: datetime


# --- Runs -----------------------------------------------------------------------------------


class RunCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: RunKind = RunKind.SOLO
    ruleset: dict[str, Any] | None = Field(
        default=None, description="Ruleset complet ou partiel (défaut : ruleset du serveur)"
    )
    ruleset_id: uuid.UUID | None = Field(
        default=None, description="Un de mes rulesets enregistrés (exclusif avec `ruleset`)"
    )


class StarterIn(BaseModel):
    champion: int = Field(ge=1)


class MemberView(BaseModel):
    user_id: uuid.UUID
    display_name: str
    avatar_url: str | None
    role: MemberRole
    eliminated: bool
    in_game: bool = Field(description="Partie en cours détectée par spectator pour cette run")
    alive: list[int]
    dead: list[int]
    starter_offer: list[int] | None
    current_game: PendingGame | None
    next_game: NextGameInfo | None
    paused_since: datetime | None = Field(
        default=None, description="Début de la pause en cours : ses parties ne comptent pas"
    )


class SyncView(BaseModel):
    accounts: int = Field(description="Comptes Riot interrogés")
    in_game: int = Field(description="Comptes actuellement en partie")
    processed: int = Field(description="Parties terminées traitées tout de suite")
    waiting: int = Field(description="Parties terminées pas encore publiées par Riot")


class RunView(BaseModel):
    id: uuid.UUID
    name: str
    kind: RunKind
    status: RunStatus
    my_role: MemberRole
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    end_reason: str | None
    seed_commitment: str
    seed: str | None = Field(description="Graine révélée une fois la run terminée")
    previous_run_id: uuid.UUID | None
    ruleset: dict[str, Any]
    members: list[MemberView]


class GameView(Out):
    match_id: str
    member_user_id: uuid.UUID
    event_seq: int
    status: str
    reason: str | None
    champion_key: int | None
    queue_id: int | None
    win: bool | None
    game_type: str | None
    ordinal: int | None
    live: bool | None
    kills: dict[str, Any]
    captured: list[Any]
    manual: bool
    occurred_at: datetime


class EffectView(Out):
    event_seq: int
    idx: int
    type: str
    payload: dict[str, Any]
    occurred_at: datetime


class EventView(BaseModel):
    seq: int
    type: str
    payload: dict[str, Any] | None
    original_payload: dict[str, Any]
    corrected: bool
    actor_user_id: uuid.UUID | None
    reason: str | None
    occurred_at: datetime


class InviteIn(BaseModel):
    max_uses: int | None = Field(default=None, ge=1, le=100)
    expires_in_hours: int | None = Field(default=168, ge=1, le=24 * 90)


class InviteView(Out):
    id: uuid.UUID
    max_uses: int | None
    uses: int
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class InviteCreated(InviteView):
    code: str


class InvitePreview(BaseModel):
    run_id: uuid.UUID
    run_name: str
    kind: RunKind
    status: RunStatus
    member_count: int


class ManualGameIn(BaseModel):
    member_id: uuid.UUID
    champion: int = Field(ge=1)
    queue_id: int = 420
    win: bool
    remake: bool = False
    kills: dict[int, int] = Field(default_factory=dict[int, int])
    match_id: str | None = Field(default=None, max_length=32)
    reason: str = Field(min_length=1, max_length=500)


class CorrectionIn(BaseModel):
    target_seq: int = Field(ge=1)
    payload: dict[str, Any] | None = Field(description="Événement corrigé ; null pour l'annuler")


class CorrectionApplyIn(CorrectionIn):
    reason: str = Field(min_length=1, max_length=500)


class MemberDiffView(BaseModel):
    member_id: str
    alive_before: list[int]
    alive_after: list[int]
    dead_before: list[int]
    dead_after: list[int]
    eliminated_before: bool
    eliminated_after: bool


class SkippedEventView(BaseModel):
    seq: int
    type: str
    code: str
    message: str


class CorrectionPreviewView(BaseModel):
    target_seq: int
    status_before: RunStatus
    status_after: RunStatus
    has_changes: bool
    members: list[MemberDiffView]
    skipped: list[SkippedEventView]


class AuthConfig(BaseModel):
    discord: bool
    dev_login: bool


class RulesetIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    config: dict[str, Any] = Field(default_factory=dict[str, Any])
    parent_id: uuid.UUID | None = None


class RulesetView(Out):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    schema_version: int
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ChampionView(Out):
    key: int
    slug: str
    name: str
    image: str
    ddragon_version: str
