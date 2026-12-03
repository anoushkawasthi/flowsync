"""Whether two sentences settle the same thing."""

import pytest

from buildberry.notes.words import same_choice


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Login sessions will be stored in Postgres", "Login sessions are stored in Postgres."),
        ("Store login sessions in Postgres", "Login sessions are kept in Postgres, not Redis."),
        ("Use REST for the API", "The API uses REST instead of GraphQL"),
    ],
)
def test_the_same(one: str, other: str) -> None:
    assert same_choice(one, other) and same_choice(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Login sessions are stored in Redis", "Login sessions are stored in Postgres, not Redis"),
        ("Move sessions from Redis to Postgres", "Move sessions from Postgres to Redis"),
        ("Don't store sessions in Postgres", "Store sessions in Postgres"),
        ("Allow 100 requests per minute", "Allow 200 requests per minute"),
        ("Store data in Postgres", "Store session data in Postgres"),
        ("", "Use it"),
        ("Use it", "Keep it"),
    ],
)
def test_not_the_same(one: str, other: str) -> None:
    assert not same_choice(one, other) and not same_choice(other, one)
