"""Reset token hashing and entropy."""

import hashlib

from optometry.auth.password_reset import (
    RESET_TOKEN_TTL_MINUTES,
    TOKEN_BYTES,
    hash_reset_token,
)


# checks the stored value is a sha-256 hash of the raw token
def test_hash_matches_sha256() -> None:
    raw = "a-reset-token"

    assert hash_reset_token(raw) == hashlib.sha256(raw.encode("utf-8")).hexdigest()


# checks the hash is the fixed width the column was sized for
def test_hash_fits_the_column() -> None:
    assert len(hash_reset_token("x")) == 64


# checks hashing is stable, since it is the lookup key
def test_hash_is_deterministic() -> None:
    assert hash_reset_token("same") == hash_reset_token("same")


# checks different tokens do not collide
def test_different_tokens_hash_differently() -> None:
    assert hash_reset_token("one") != hash_reset_token("two")


# checks the token carries enough entropy to resist guessing
def test_token_entropy_is_sufficient() -> None:
    # 32 bytes is 256 bits, which is not brute-forceable
    assert TOKEN_BYTES >= 32


# checks the lifetime is short enough to limit a leaked inbox
def test_token_lifetime_is_short() -> None:
    assert 0 < RESET_TOKEN_TTL_MINUTES <= 60
