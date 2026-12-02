import pytest

from buildberry.claude import Checker, find_quote

SAID = "Toh  sessions “Postgres” mein hi rahenge — Redis nahi."


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("sessions", "sessions"),
        ('toh sessions "postgres" mein', "Toh  sessions “Postgres” mein"),
        ("rahenge - Redis nahi.", "rahenge — Redis nahi."),
        ("Redis haan", None),
        ("session", None),  # half a word
        ("—", None),
        ("", None),
        ("sessions mein", None),  # words left out
    ],
)
def test_quotes_are_found_as_they_stand_in_the_text(words: str, found: str | None) -> None:
    assert find_quote(words, SAID) == found


def test_code_is_quoted_exactly() -> None:
    line = "  const socket = new WebSocket(`/orders/${id}/live`);"
    assert find_quote("new WebSocket(`/orders/${id}/live`)", line) == "new WebSocket(`/orders/${id}/live`)"
    assert find_quote("new WebSocket(`/orders/${x}/live`)", line) is None
    assert find_quote(r"import x from \"redis\";", 'import x from "redis";') == 'import x from "redis";'


def test_what_isnt_there_is_counted() -> None:
    checker = Checker()
    assert checker.known("decision-a", {"decision-a"})
    assert not checker.known("decision-b", {"decision-a"})
    assert checker.quote("Redis", "Postgres", "no Redis") == "Redis"
    assert checker.quote("Mongo", "Postgres", "no Redis") is None
    assert [(one.kind, one.value) for one in checker.dropped] == [("id", "decision-b"), ("quote", "Mongo")]
