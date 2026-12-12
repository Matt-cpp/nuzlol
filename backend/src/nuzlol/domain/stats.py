"""Statistiques d'une run et records d'un joueur, calculés à partir des projections."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.db.models import RosterEntry, Run, RunGame, RunMember
from nuzlol.engine.state import RunKind, RunStatus


@dataclass
class ChampionStats:
    champion: int
    status: str
    source: str
    acquired_at: datetime
    died_at: datetime | None
    games: int = 0
    wins: int = 0
    losses: int = 0
    kills: int = 0
    captures: int = 0
    lifetime_games: int = 0
    """Parties valides jouées par le joueur pendant que ce champion était vivant."""


@dataclass
class MemberStats:
    member_id: uuid.UUID
    games: int = 0
    wins: int = 0
    losses: int = 0
    kills: int = 0
    captures: int = 0
    deaths: int = 0
    champions: list[ChampionStats] = field(default_factory=list[ChampionStats])


async def run_stats(session: AsyncSession, run_id: uuid.UUID) -> list[MemberStats]:
    members = (
        await session.scalars(
            select(RunMember.user_id)
            .where(RunMember.run_id == run_id)
            .order_by(RunMember.joined_at)
        )
    ).all()
    games = (
        await session.scalars(
            select(RunGame)
            .where(RunGame.run_id == run_id, RunGame.status == "valid")
            .order_by(RunGame.occurred_at)
        )
    ).all()
    roster = (await session.scalars(select(RosterEntry).where(RosterEntry.run_id == run_id))).all()

    games_by_member: dict[uuid.UUID, list[RunGame]] = defaultdict(list)
    for game in games:
        games_by_member[game.member_user_id].append(game)

    result: list[MemberStats] = []
    for member_id in members:
        own_games = games_by_member[member_id]
        stats = MemberStats(member_id=member_id)
        for game in own_games:
            stats.games += 1
            stats.wins += bool(game.win)
            stats.losses += not game.win
            stats.kills += sum(int(n) for n in game.kills.values())
        for entry in sorted(
            (e for e in roster if e.member_user_id == member_id), key=lambda e: e.acquired_at
        ):
            champ = ChampionStats(
                champion=entry.champion_key,
                status=entry.status,
                source=entry.source,
                acquired_at=entry.acquired_at,
                died_at=entry.died_at,
            )
            for game in own_games:
                if game.champion_key == entry.champion_key:
                    champ.games += 1
                    champ.wins += bool(game.win)
                    champ.losses += not game.win
                    champ.kills += sum(int(n) for n in game.kills.values())
                    champ.captures += len(game.captured)
                # Durée de vie : parties jouées après son arrivée, jusqu'à sa mort comprise.
                if game.occurred_at > entry.acquired_at and (
                    entry.died_at is None or game.occurred_at <= entry.died_at
                ):
                    champ.lifetime_games += 1
            stats.captures += entry.source != "starter"
            stats.deaths += entry.status == "dead"
            stats.champions.append(champ)
        result.append(stats)
    return result


@dataclass
class RunRecord:
    run_id: uuid.UUID
    name: str
    kind: RunKind
    status: RunStatus
    started_at: datetime | None
    ended_at: datetime | None
    previous_run_id: uuid.UUID | None
    games: int = 0
    wins: int = 0
    captures: int = 0
    deaths: int = 0


@dataclass
class ChampionTotal:
    champion: int
    games: int = 0
    wins: int = 0
    kills: int = 0


@dataclass
class Records:
    runs: list[RunRecord]
    champions: list[ChampionTotal]
    longest_run: uuid.UUID | None
    most_captures: uuid.UUID | None


async def user_records(session: AsyncSession, user_id: uuid.UUID) -> Records:
    runs = (
        await session.scalars(
            select(Run)
            .join(RunMember, RunMember.run_id == Run.id)
            .where(RunMember.user_id == user_id)
            .order_by(Run.created_at.desc())
        )
    ).all()
    run_ids = [r.id for r in runs]
    games = (
        await session.scalars(
            select(RunGame).where(
                RunGame.run_id.in_(run_ids),
                RunGame.member_user_id == user_id,
                RunGame.status == "valid",
            )
        )
    ).all()
    roster = (
        await session.scalars(
            select(RosterEntry).where(
                RosterEntry.run_id.in_(run_ids), RosterEntry.member_user_id == user_id
            )
        )
    ).all()

    records = {
        r.id: RunRecord(r.id, r.name, r.kind, r.status, r.started_at, r.ended_at, r.previous_run_id)
        for r in runs
    }
    champions: dict[int, ChampionTotal] = {}
    for game in games:
        record = records[game.run_id]
        record.games += 1
        record.wins += bool(game.win)
        if game.champion_key is not None:
            total = champions.setdefault(game.champion_key, ChampionTotal(game.champion_key))
            total.games += 1
            total.wins += bool(game.win)
            total.kills += sum(int(n) for n in game.kills.values())
    for entry in roster:
        records[entry.run_id].captures += entry.source != "starter"
        records[entry.run_id].deaths += entry.status == "dead"

    played = [r for r in records.values() if r.games]
    longest = max(played, key=lambda r: r.games, default=None)
    most = max((r for r in played if r.captures), key=lambda r: r.captures, default=None)
    return Records(
        runs=list(records.values()),
        champions=sorted(champions.values(), key=lambda c: (-c.games, c.champion)),
        longest_run=longest.run_id if longest else None,
        most_captures=most.run_id if most else None,
    )
