from __future__ import annotations

import pytest

from nuzlol.settings import Settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", []), ("123", ["123"]), ("123, 456 ,", ["123", "456"])],
)
def test_allowed_discord_ids_from_env(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: list[str]
) -> None:
    monkeypatch.setenv("ALLOWED_DISCORD_IDS", raw)
    assert Settings(_env_file=None).allowed_discord_ids == expected  # pyright: ignore[reportCallIssue]


def test_public_origin_and_secure_cookies() -> None:
    settings = Settings(_env_file=None, public_url="https://nuzlol.example/app")  # pyright: ignore[reportCallIssue]
    assert settings.public_origin == "https://nuzlol.example"
    assert settings.secure_cookies
