from __future__ import annotations

from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nuzlol.engine.rng import Rng, new_seed, seed_commitment

SEED = bytes(range(32))


def test_unit_is_deterministic_and_in_range() -> None:
    a, b = Rng(SEED), Rng(SEED)
    for i in range(200):
        value = a.unit(f"ctx:{i}")
        assert value == b.unit(f"ctx:{i}")
        assert 0.0 <= value < 1.0


def test_different_seeds_or_contexts_differ() -> None:
    assert Rng(SEED).unit("x") != Rng(bytes(32)).unit("x")
    assert Rng(SEED).unit("x") != Rng(SEED).unit("y")


def test_draw_order_does_not_matter() -> None:
    rng = Rng(SEED)
    first = rng.unit("a")
    rng.unit("b")
    assert rng.unit("a") == first


def test_short_seed_rejected() -> None:
    with pytest.raises(ValueError, match="16 octets"):
        Rng(b"court")


def test_commitment_is_sha256_hex() -> None:
    seed = new_seed()
    assert len(seed) == 32
    assert len(seed_commitment(seed)) == 64
    assert seed_commitment(seed) == seed_commitment(seed)


def test_weighted_choice_follows_weights() -> None:
    rng = Rng(SEED)
    counts = Counter(rng.weighted_choice(f"w:{i}", [1, 2], [3.0, 1.0])[0] for i in range(4000))
    assert 0.70 < counts[1] / 4000 < 0.80


def test_weighted_choice_never_picks_zero_weight() -> None:
    rng = Rng(SEED)
    picks = {rng.weighted_choice(f"z:{i}", [1, 2, 3], [0.0, 1.0, 0.0])[0] for i in range(300)}
    assert picks == {2}


@pytest.mark.parametrize(
    ("items", "weights"),
    [([], []), ([1], [1.0, 2.0]), ([1, 2], [0.0, 0.0]), ([1], [-1.0])],
)
def test_weighted_choice_rejects_bad_input(items: list[int], weights: list[float]) -> None:
    with pytest.raises(ValueError, match="Tirage pondéré"):
        Rng(SEED).weighted_choice("ctx", items, weights)


@given(
    st.lists(st.integers(1, 1000), min_size=1, max_size=60, unique=True),
    st.integers(0, 70),
    st.text(max_size=20),
)
def test_sample_returns_distinct_members(items: list[int], k: int, context: str) -> None:
    result, values = Rng(SEED).sample(context, items, k)
    assert len(result) == min(k, len(items)) == len(values)
    assert len(set(result)) == len(result)
    assert set(result) <= set(items)
