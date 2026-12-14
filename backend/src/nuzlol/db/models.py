"""Modèles SQLAlchemy.

Source de vérité d'une run : `run_events` (journal append-only) et `run_event_corrections`
(corrections de l'owner). `runs.state` est un instantané de l'état du moteur, et
`run_effects`, `roster_entries`, `run_games` sont des projections : elles se reconstruisent
toutes en rejouant le journal.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from nuzlol.db.base import Base, CreatedAtMixin, utcnow
from nuzlol.engine.state import RunKind, RunStatus


def _enum_values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


def str_enum(enum: type[StrEnum], name: str) -> Enum:
    """Enum stocké en VARCHAR + CHECK (évite les types ENUM natifs, pénibles à migrer)."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=_enum_values,
    )


def json_list() -> Any:
    return text("'[]'::jsonb")


def json_object() -> Any:
    return text("'{}'::jsonb")


class MemberRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    EXPIRED = "expired"


class IngestStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


# --- Comptes -----------------------------------------------------------------------------------


class User(CreatedAtMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    discord_id: Mapped[str] = mapped_column(String(32), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    active_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL", use_alter=True)
    )
    unowned_champions: Mapped[list[Any]] = mapped_column(default=list, server_default=json_list())
    last_login_at: Mapped[datetime | None]


class Session(CreatedAtMixin, Base):
    __tablename__ = "sessions"

    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime]
    last_seen_at: Mapped[datetime | None]


class RiotAccount(CreatedAtMixin, Base):
    __tablename__ = "riot_accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    puuid: Mapped[str] = mapped_column(String(100), unique=True)
    game_name: Mapped[str] = mapped_column(String(32))
    tag_line: Mapped[str] = mapped_column(String(8))
    platform: Mapped[str] = mapped_column(String(8))
    profile_icon_id: Mapped[int | None]
    summoner_level: Mapped[int | None]
    verified_at: Mapped[datetime]
    last_synced_at: Mapped[datetime | None]


class RiotVerification(CreatedAtMixin, Base):
    __tablename__ = "riot_verifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    puuid: Mapped[str] = mapped_column(String(100))
    game_name: Mapped[str] = mapped_column(String(32))
    tag_line: Mapped[str] = mapped_column(String(8))
    expected_icon_id: Mapped[int]
    expires_at: Mapped[datetime]
    status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "verification_status"), default=VerificationStatus.PENDING
    )


# --- Données statiques et rulesets ---------------------------------------------------------------


class Champion(Base):
    __tablename__ = "champions"

    key: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    image: Mapped[str] = mapped_column(String(128))
    ddragon_version: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class RulesetRecord(CreatedAtMixin, Base):
    """Ruleset enregistré, modifiable. Une run en garde une copie figée."""

    __tablename__ = "rulesets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rulesets.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(80))
    schema_version: Mapped[int]
    config: Mapped[dict[str, Any]]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


# --- Runs ----------------------------------------------------------------------------------------


class Run(CreatedAtMixin, Base):
    __tablename__ = "runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[RunKind] = mapped_column(str_enum(RunKind, "run_kind"))
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "run_status"), default=RunStatus.LOBBY, index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    ruleset_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rulesets.id", ondelete="SET NULL")
    )
    ruleset_snapshot: Mapped[dict[str, Any]]
    previous_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"),
        unique=True,  # une run terminée n'est relancée qu'une fois
    )
    seed: Mapped[bytes] = mapped_column(LargeBinary)
    seed_commitment: Mapped[str] = mapped_column(String(64))
    state: Mapped[dict[str, Any]]
    last_seq: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None] = mapped_column(String(64))


class RunMember(Base):
    __tablename__ = "run_members"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[MemberRole] = mapped_column(str_enum(MemberRole, "member_role"))
    joined_at: Mapped[datetime] = mapped_column(default=utcnow)
    eliminated: Mapped[bool] = mapped_column(Boolean, default=False)


class MemberPause(Base):
    """Période pendant laquelle un joueur a mis sa participation à une run en pause : les
    parties qu'il commence pendant cette période ne comptent pas. `ended_at` nul : en cours."""

    __tablename__ = "member_pauses"
    __table_args__ = (
        Index("ix_member_pauses_member", "run_id", "user_id"),
        Index(
            "uq_member_pauses_open",
            "run_id",
            "user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]


class RunInvite(CreatedAtMixin, Base):
    __tablename__ = "run_invites"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime | None]
    max_uses: Mapped[int | None]
    uses: Mapped[int] = mapped_column(default=0)
    revoked_at: Mapped[datetime | None]


class RunEvent(Base):
    """Journal append-only : une ligne n'est jamais modifiée (voir les corrections)."""

    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    seq: Mapped[int]
    type: Mapped[str] = mapped_column(String(48))
    payload: Mapped[dict[str, Any]]
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime]
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow)


class RunEventCorrection(CreatedAtMixin, Base):
    """Correction d'un événement par l'owner. `payload` nul : l'événement est annulé."""

    __tablename__ = "run_event_corrections"
    __table_args__ = (Index("ix_run_event_corrections_target", "run_id", "target_seq"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    target_seq: Mapped[int]
    payload: Mapped[dict[str, Any] | None]
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reason: Mapped[str] = mapped_column(Text)


class RunEffect(Base):
    """Effets produits par chaque événement (historique, tirages, notifications)."""

    __tablename__ = "run_effects"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    event_seq: Mapped[int] = mapped_column(primary_key=True)
    idx: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(48), index=True)
    payload: Mapped[dict[str, Any]]
    occurred_at: Mapped[datetime]


class RosterEntry(Base):
    __tablename__ = "roster_entries"
    __table_args__ = (UniqueConstraint("run_id", "member_user_id", "champion_key"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    champion_key: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))
    acquired_match_id: Mapped[str | None] = mapped_column(String(32))
    acquired_at: Mapped[datetime]
    died_match_id: Mapped[str | None] = mapped_column(String(32))
    died_at: Mapped[datetime | None]
    death_reason: Mapped[str | None] = mapped_column(String(16))


class RunGame(Base):
    __tablename__ = "run_games"
    __table_args__ = (
        UniqueConstraint("run_id", "member_user_id", "match_id"),
        CheckConstraint(
            "status IN ('valid', 'invalid', 'ignored', 'cancelled')", name="status_values"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    match_id: Mapped[str] = mapped_column(String(32))
    event_seq: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(48))
    champion_key: Mapped[int | None]
    queue_id: Mapped[int | None]
    win: Mapped[bool | None]
    game_type: Mapped[str | None] = mapped_column(String(16))
    ordinal: Mapped[int | None]
    live: Mapped[bool | None]
    kills: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=json_object())
    captured: Mapped[list[Any]] = mapped_column(default=list, server_default=json_list())
    manual: Mapped[bool] = mapped_column(default=False)
    occurred_at: Mapped[datetime]


# --- Intégration Riot (worker) -------------------------------------------------------------------


class LiveGame(Base):
    """Partie en cours vue par spectator. `run_id` : run ciblée, figée à la détection."""

    __tablename__ = "live_games"

    riot_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("riot_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    match_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    champion_key: Mapped[int]
    queue_id: Mapped[int]
    detected_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]


class IngestJob(CreatedAtMixin, Base):
    __tablename__ = "ingest_jobs"
    __table_args__ = (
        UniqueConstraint("puuid", "match_id"),
        Index("ix_ingest_jobs_due", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    puuid: Mapped[str] = mapped_column(String(100))
    match_id: Mapped[str] = mapped_column(String(32))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    status: Mapped[IngestStatus] = mapped_column(
        str_enum(IngestStatus, "ingest_status"), default=IngestStatus.PENDING
    )
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class RiotCache(Base):
    """Réponses Riot immuables (match et timeline d'une partie terminée)."""

    __tablename__ = "riot_cache"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    payload: Mapped[dict[str, Any]]
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)
