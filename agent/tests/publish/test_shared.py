"""Nothing private gets into the file, whatever the record says."""

import json
from typing import Any

import pytest

from buildberry.contracts.decision import (
    Condition,
    Covers,
    DecisionMoment,
    DecisionRecord,
    NumberCheck,
    PrivateDecision,
    RejectedOption,
    SharedDecision,
)
from buildberry.notes.names import People
from buildberry.publish.shared import for_the_repo, people_named

from .conftest import decided

SAID = "Asha, Redis hata do, sessions Postgres mein hi rakhte hain"
PRIVATE = PrivateDecision(
    owner="Zubin Patel",
    confirmed_by="Meher",
    moment=DecisionMoment(
        words=SAID, speaker="Asha Verma", start=98_701, end=99_702, clip="clip-voice-7", no_clip=None
    ),
)
ODD = [
    "ASHA said it, and asha's right",
    "Áshá and A\u0301sha",
    "As\u200bha, A\u00adsha, \u202eAsha",
    "\uff21\uff53\uff48\uff41 in wide letters",
    "asha_queue, @asha, AshaVerma, asha2, (Verma)",
    "Asha\nVerma\tand Asha  Verma",
    "Write to asha.v@example.com or meher@example.co.in",
    f"They said: “{SAID.upper()}”.",
    f"{SAID.replace(' ', chr(10))}",
    '", "private": {"owner": "Zubin"}, "x": "',
    '"}\n{"owner": "Meher"}',
    "Zubin Patel (backend) and Meher agreed",
]


def everywhere(text: str) -> DecisionRecord:
    """A record with this in every place that takes a text."""
    shared = SharedDecision(
        id="decision-sessions",
        title=text,
        choice=text,
        why=text,
        rejected=(RejectedOption(option=text, why=text),),
        status="final",
        conditions=(
            Condition(text=text, check=NumberCheck(what=text, comparison="below", value=1000)),
            Condition(text="While it's small.", check=NumberCheck(what=text, comparison="below", value=1000)),
        ),
        covers=Covers(files=(text, "src/login.ts"), areas=(text, "login")),
        decided_at="2026-12-02T15:00:00+05:30",  # type: ignore[arg-type]
        meeting_id="meeting-2026-12-02-asha-s-login",
    )
    return DecisionRecord(shared=shared, private=PRIVATE)


def file_of(record: DecisionRecord, *people: str) -> str:
    return for_the_repo(record, People({*people, *people_named(record)})).model_dump_json()


def letters(text: str) -> str:
    """Only the letters, as a person reads them."""
    return "".join(one for one in People(()).out_of(text).casefold() if one.isalnum())


@pytest.mark.parametrize("text", ODD)
def test_no_name_quote_or_voice_gets_through(text: str) -> None:
    file = file_of(everywhere(text))
    values = json.loads(file)
    assert values.keys() == SharedDecision.model_fields.keys(), "no other field can be added"
    plain = letters(file)
    for private in ("asha", "áshá", "verma", "zubin", "patel", "meher", "clipvoice", "98701", "99702"):
        assert private not in plain
    assert "example.co" not in file
    assert values["meeting_id"] is None
    assert values["covers"]["files"][-1] == "src/login.ts"
    assert values["title"] and values["choice"]
    without_title = {name: value for name, value in values.items() if name not in ("title", "choice")}
    assert "hatadosessionspostgres" not in letters(json.dumps(without_title))


def test_the_words_it_was_decided_with_stay_out() -> None:
    record = everywhere(f"Sessions: {SAID}").model_copy(update={"private": PRIVATE})
    record = record.model_copy(update={"shared": record.shared.model_copy(update={"title": "Sessions in Postgres"})})
    values = json.loads(file_of(record))
    assert "hata do" not in str(values)
    assert values["choice"] == "Sessions in Postgres"
    assert (values["why"], values["rejected"]) == ("", [])
    assert values["conditions"] == [{"text": "While it's small.", "check": None}]


@pytest.mark.parametrize(
    ("people", "text"),
    [
        ((), "Keep sessions in Postgres. It's one server less (and it's free)."),
        (("Asha", "Dev"), "Natasha's development server: 10⁶ rows, ½ of them “old”, café, user_id, next@16.0.0."),
        (("Al", "Rahul from backend", "The Boss"), "The backend starts from all of the replies."),
    ],
)
def test_everything_else_stays_as_it_was_written(people: tuple[str, ...], text: str) -> None:
    record = decided("sessions", title=text, choice=text, why=text)
    assert for_the_repo(record, People(people)) == record.shared


def test_a_name_becomes_a_teammate() -> None:
    values: dict[str, Any] = {"choice": "Asha keeps the keys. Verma backs up Asha Verma's work for Kabir."}
    shared = for_the_repo(decided("keys", **values), People({"Asha Verma", "Kabir"}))
    assert shared.choice == "A teammate keeps the keys. A teammate backs up a teammate's work for a teammate."
