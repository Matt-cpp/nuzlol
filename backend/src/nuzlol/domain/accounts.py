"""Liaison d'un compte Riot avec preuve de propriété.

1. Le joueur saisit son Riot ID (`Nom#TAG`). On résout le PUUID et on lui demande de mettre
   une icône d'invocateur de base précise, différente de l'actuelle.
2. Il clique sur « Vérifier » : si summoner-v4 renvoie bien cette icône, le compte est lié.

Un PUUID n'appartient qu'à un seul utilisateur. Si quelqu'un d'autre réussit la vérification,
le compte lui est transféré : c'est lui qui peut modifier l'icône, donc le propriétaire.
"""

from __future__ import annotations

import random
import re
import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.db.base import utcnow
from nuzlol.db.models import RiotAccount, RiotVerification, VerificationStatus
from nuzlol.riot.client import RiotClient

VERIFICATION_TTL = timedelta(minutes=15)
BASE_ICONS = range(0, 29)  # icônes disponibles sur tous les comptes
RIOT_ID = re.compile(r"^\s*(?P<name>[^#]{3,16})\s*#\s*(?P<tag>[A-Za-z0-9]{2,5})\s*$")


class AccountError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_riot_id(value: str) -> tuple[str, str]:
    match = RIOT_ID.match(value)
    if match is None:
        raise AccountError("invalid_riot_id", "Riot ID invalide : format attendu Nom#TAG")
    return match["name"].strip(), match["tag"]


async def start_verification(
    session: AsyncSession,
    riot: RiotClient,
    user_id: uuid.UUID,
    riot_id: str,
    rng: random.Random | None = None,
) -> RiotVerification:
    game_name, tag_line = parse_riot_id(riot_id)
    account = await riot.account_by_riot_id(game_name, tag_line)
    if account is None:
        raise AccountError("riot_id_not_found", "Aucun compte Riot ne correspond à ce Riot ID")
    summoner = await riot.summoner_by_puuid(account.puuid)
    if summoner is None:
        raise AccountError(
            "no_lol_profile", f"Ce compte n'a pas de profil League of Legends ({riot.platform})"
        )
    choices = [i for i in BASE_ICONS if i != summoner.profile_icon_id]
    verification = RiotVerification(
        user_id=user_id,
        puuid=account.puuid,
        game_name=account.game_name,
        tag_line=account.tag_line,
        expected_icon_id=(rng or random.SystemRandom()).choice(choices),
        expires_at=utcnow() + VERIFICATION_TTL,
        status=VerificationStatus.PENDING,
    )
    session.add(verification)
    await session.flush()
    return verification


async def check_verification(
    session: AsyncSession, riot: RiotClient, user_id: uuid.UUID, verification_id: uuid.UUID
) -> RiotAccount:
    verification = await session.get(RiotVerification, verification_id)
    if verification is None or verification.user_id != user_id:
        raise AccountError("verification_not_found", "Vérification introuvable")
    if verification.status is not VerificationStatus.PENDING:
        raise AccountError("verification_closed", "Cette vérification est terminée")
    if verification.expires_at <= utcnow():
        verification.status = VerificationStatus.EXPIRED
        raise AccountError("verification_expired", "Délai dépassé : recommence la vérification")
    summoner = await riot.summoner_by_puuid(verification.puuid)
    if summoner is None or summoner.profile_icon_id != verification.expected_icon_id:
        raise AccountError(
            "icon_mismatch",
            f"L'icône du compte n'est pas encore la n°{verification.expected_icon_id}. "
            "Change-la dans le client puis réessaie (la mise à jour peut prendre une minute).",
        )

    verification.status = VerificationStatus.VERIFIED
    existing = await session.scalar(
        select(RiotAccount).where(RiotAccount.puuid == verification.puuid)
    )
    if existing is not None and existing.user_id != user_id:
        await session.execute(delete(RiotAccount).where(RiotAccount.id == existing.id))
        await session.flush()
        existing = None
    account = existing or RiotAccount(user_id=user_id, puuid=verification.puuid)
    account.game_name = verification.game_name
    account.tag_line = verification.tag_line
    account.platform = riot.platform
    account.profile_icon_id = summoner.profile_icon_id
    account.summoner_level = summoner.summoner_level
    account.verified_at = utcnow()
    account.last_synced_at = utcnow()
    session.add(account)
    await session.flush()
    return account
