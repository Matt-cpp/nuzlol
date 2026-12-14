"""Type de partie (classique / capture) et compteur de parties.

La partie de rang `n` (parmi les parties valides) est une capture si `n >= F` et
`(n - F) % X == 0`, avec X = `capture_every` et F = `first_capture_at` (X par défaut).
Le rang est attribué à la détection puis figé.

Portée « team » : tous les membres partagent le compteur. Les parties détectées pendant que
le compteur vaut c reçoivent toutes le rang c + 1 : les membres qui jouent ensemble sont en
partie de capture en même temps et tirent chacun leur roue.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import GameCounted, GameTypeDetermined
from nuzlol.engine.events import GameDetected, GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import GameType, MemberState, RunState


class GameTypeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Parties de capture")

    capture_every: int = Field(
        default=3, ge=1, le=50, description="Une partie sur X est une capture"
    )
    first_capture_at: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="Rang de la première partie de capture (par défaut : X). 1 = dès la 1re",
    )
    counter_scope: Literal["player", "team"] = Field(
        default="team",
        description="Compteur propre à chaque joueur, ou partagé par toute l'équipe",
    )

    @property
    def first(self) -> int:
        return self.first_capture_at if self.first_capture_at is not None else self.capture_every


def is_capture(cfg: GameTypeConfig, ordinal: int) -> bool:
    return ordinal >= cfg.first and (ordinal - cfg.first) % cfg.capture_every == 0


def game_type_for(cfg: GameTypeConfig, ordinal: int) -> GameType:
    return GameType.CAPTURE if is_capture(cfg, ordinal) else GameType.CLASSIC


def games_until_capture(cfg: GameTypeConfig, ordinal: int) -> int:
    """Nombre de parties valides avant la partie de capture (0 : `ordinal` en est une)."""
    if ordinal <= cfg.first:
        return cfg.first - ordinal
    return (-(ordinal - cfg.first)) % cfg.capture_every


def scope_key(cfg: GameTypeConfig, member_id: str) -> str:
    return "team" if cfg.counter_scope == "team" else member_id


def next_ordinal(cfg: GameTypeConfig, state: RunState, member: MemberState) -> int:
    """Rang de la prochaine partie du membre.

    Une partie déjà en attente pour ce même membre (terminée mais pas encore traitée) est
    supposée valide : la partie suivante prend le rang d'après. Sauf si elle est jouée avec
    un champion hors roster ou mort : elle sera invalide, elle ne prend donc pas de rang.
    """
    base = state.counters.get(scope_key(cfg, member.member_id), 0)
    own_pending = max(
        (p.ordinal for p in member.pending.values() if member.is_alive(p.champion)), default=0
    )
    return max(base, own_pending) + 1


class GameTypeRule(Rule):
    key = "game_type"
    title = "Parties de capture"
    config_model = GameTypeConfig

    def _determine(
        self, ctx: Context, member_id: str, match_id: str, champion: int, live: bool
    ) -> None:
        cfg = ctx.cfg(GameTypeConfig)
        member = ctx.member(member_id)
        ordinal = next_ordinal(cfg, ctx.state, member)
        ctx.emit(
            GameTypeDetermined(
                member_id=member_id,
                match_id=match_id,
                ordinal=ordinal,
                game_type=game_type_for(cfg, ordinal),
                champion=champion,
                live=live,
            )
        )

    def _load_pending(self, ctx: Context, member_id: str, match_id: str) -> None:
        pending = ctx.member(member_id).pending[match_id]
        game = ctx.require_game()
        game.ordinal = pending.ordinal
        game.game_type = pending.game_type
        game.live = pending.live

    @on(GameDetected, Phase.ASSIGN)
    def detected(self, ctx: Context, event: GameDetected) -> None:
        self._determine(ctx, event.member_id, event.match_id, event.champion, live=True)
        self._load_pending(ctx, event.member_id, event.match_id)

    @on(GameFinished, Phase.ASSIGN)
    def finished(self, ctx: Context, event: GameFinished) -> None:
        # Partie manquée par spectator : son type est déterminé maintenant (live=False).
        if event.match_id not in ctx.member(event.member_id).pending:
            self._determine(ctx, event.member_id, event.match_id, event.champion, live=False)
        self._load_pending(ctx, event.member_id, event.match_id)

    @on(GameFinished, Phase.COUNT)
    def count(self, ctx: Context, event: GameFinished) -> None:
        game = ctx.require_game()
        assert game.ordinal is not None
        game.status = "valid"
        scope = scope_key(ctx.cfg(GameTypeConfig), event.member_id)
        ctx.emit(GameCounted(scope=scope, ordinal=game.ordinal))
