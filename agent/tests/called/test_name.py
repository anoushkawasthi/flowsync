"""Who's spoken to, counted on lists of lines.

The lists were written before the code, except for what's under "Harder ones" and "More talk about it". Those lines
come from a second set, written after the first count. `unclear.toml` has the lines of that set which the words alone
get wrong.
"""

import tomllib
from pathlib import Path

import pytest

from buildberry.brand import brand
from buildberry.called.calls import called_settings
from buildberry.called.name import Name, agents_name

HERE = Path(__file__).parent


def with_names(text: str, agent: str | None = None) -> str:
    names = brand()
    others = {"product": names.product, "site": names.site, "pr_check": names.pr_check, "extension": names.extension}
    for place, other in others.items():
        text = text.replace(f"{{{place}}}", other.name)
    return text.replace("{agent}", agent or names.agent.name)


def listed(file: str) -> list[str]:
    lines = (HERE / file).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


CALLS, NOT_CALLS = listed("calls.txt"), listed("not_calls.txt")
UNCLEAR = tomllib.loads((HERE / "unclear.toml").read_text(encoding="utf-8"))
WHILE_SPEAKING = tomllib.loads((HERE / "while_speaking.toml").read_text(encoding="utf-8"))


@pytest.fixture
def name() -> Name:
    return agents_name(called_settings().misheard)


def test_every_call_is_heard(name: Name) -> None:
    assert [line for line in CALLS if not name.said(with_names(line))] == []


def test_however_its_name_is_misheard(name: Name) -> None:
    for misheard in called_settings().misheard:
        assert [line for line in CALLS if not name.said(with_names(line, misheard))] == []


def test_nothing_else_calls_it(name: Name) -> None:
    assert [line for line in NOT_CALLS if name.said(with_names(line))] == []


def test_what_the_words_alone_get_wrong(name: Name) -> None:
    assert [line for line in UNCLEAR["taken_as_calls"] if not name.said(with_names(line))] == []
    assert [line for line in UNCLEAR["not_heard"] if name.said(with_names(line))] == []


def test_any_other_name_works_as_well() -> None:
    name = Name("Bholanath", ("bolanath",))
    assert [line for line in CALLS if not name.said(with_names(line, "Bholanath"))] == []
    assert [line for line in NOT_CALLS if name.said(with_names(line, "Bholanath"))] == []


def test_its_name_in_hindi_script() -> None:
    name = Name("Bholanath")
    said = name.said("हे भोलानाथ, Redis क्यों reject किया था?")
    assert said is not None
    assert (said.kind, said.words) == ("question", "Redis kyun reject kiya tha?")
    assert name.said("Postgres क्यों, भोलानाथ?")


def test_a_name_that_its_own_is_a_part_of() -> None:
    name = Name("Berry", others=("Berry Board",))
    assert name.said("Berry Board, kya yeh khul raha hai?") is None
    assert name.said("Berry, kya yeh khul raha hai?")


@pytest.mark.parametrize(
    ("line", "kind", "words", "rest"),
    [
        (
            "Haan, final. {agent}, note kar lo, CI Meera dekhegi.",
            "order",
            "note kar lo, CI Meera dekhegi.",
            "Haan, final.",
        ),
        ("{agent}, note kar lo. CI Meera dekhegi.", "order", "note kar lo. CI Meera dekhegi.", ""),
        ("Haan {agent}, yeh final hai.", "order", "yeh final hai.", "Haan"),
        ("{agent}, yeh final hai. Ab frontend. Next ya Vite?", "order", "yeh final hai.", "Ab frontend. Next ya Vite?"),
        (
            "Chalo. Redis kyun nahi, {agent}? Mujhe yaad nahi.",
            "question",
            "Redis kyun nahi?",
            "Chalo. Mujhe yaad nahi.",
        ),
        ("Redis kyun hataya tha? {agent}?", "question", "Redis kyun hataya tha?", ""),
        ("{agent}, is baat ko record kar lo.", "order", "is baat ko record kar lo.", ""),
        ("{agent}, yeh idea planning doc mein daal do.", "order", "yeh idea planning doc mein daal do.", ""),
        ("{agent}, planning doc me isko bhi add kar dena.", "order", "planning doc me isko bhi add kar dena.", ""),
        (
            "{agent}, can you put this in the planning doc?",
            "order",
            "can you put this in the planning doc?",
            "",
        ),
        ("{agent}, planning doc mein kya kya hai?", "question", "planning doc mein kya kya hai?", ""),
        ("{agent}, planning doc kaafi lamba hai.", "unfinished", "planning doc kaafi lamba hai.", ""),
        ("{agent}, make the hosting one final.", "order", "make the hosting one final.", ""),
        ("{agent}, iska koi record hai kya?", "question", "iska koi record hai kya?", ""),
        ("{agent}, ruko, yaad aa gaya.", "stop", "ruko, yaad aa gaya.", ""),
        ("{agent}, ek minute, Redis kyun hataya tha?", "question", "Redis kyun hataya tha?", ""),
        ("{agent}, uh, ruko.", "stop", "ruko.", ""),
        (
            "The work has started, and {agent}, what is the rate limit?",
            "question",
            "what is the rate limit?",
            "The work has started",
        ),
        ("We'll go with {agent}, uh, and finalize Postgres.", "order", "and finalize Postgres.", "We'll go with"),
        ("Hey {agent}", "bare", "", ""),
        ("{agent}, login ke liye humne", "unfinished", "login ke liye humne", ""),
    ],
)
def test_which_words_are_for_it(name: Name, line: str, kind: str, words: str, rest: str) -> None:
    said = name.said(with_names(line))
    assert said is not None
    assert (said.kind, said.words, said.rest) == (kind, words, rest)


def test_what_stops_it_while_it_speaks(name: Name) -> None:
    assert [line for line in WHILE_SPEAKING["stops"] if not name.stops(with_names(line))] == []
    assert [line for line in WHILE_SPEAKING["goes_on"] if name.stops(with_names(line))] == []
