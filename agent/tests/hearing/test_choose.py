"""One setting picks the service, and the words it should expect."""

from datetime import UTC, datetime

import pytest

from buildberry.brand import brand
from buildberry.contracts.events import Meeting, ServiceHealth
from buildberry.hearing.choose import hearing_for
from buildberry.hearing.sarvam import Sarvam
from buildberry.hearing.script import ScriptedHearing
from buildberry.hearing.soniox import Soniox
from buildberry.hearing.words import hearing_settings, words_of

MEETING = Meeting(
    id="meeting-1",
    title="Login",
    mode="recording",
    people=("Asha",),
    words=("Kafka",),
    began_at=datetime.now(UTC),
    length=None,
)


@pytest.fixture(autouse=True)
def keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_SONIOX_KEY", "one")
    monkeypatch.setenv("BUILDBERRY_SARVAM_KEY", "two")


@pytest.mark.parametrize(("setting", "kind"), [("soniox", Soniox), ("sarvam", Sarvam), ("off", ScriptedHearing)])
def test_one_setting_picks_the_service(monkeypatch: pytest.MonkeyPatch, setting: str, kind: type) -> None:
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", setting)
    assert type(hearing_for(MEETING, lambda health: None)) is kind


def test_the_dialogue_keeps_its_known_text_unless_a_setting_says_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", "soniox")
    assert type(hearing_for(MEETING, lambda health: None, "corrected")) is ScriptedHearing
    monkeypatch.setenv("BUILDBERRY_HEARING_HEAR_THE_DIALOGUE", "true")
    assert type(hearing_for(MEETING, lambda health: None, "corrected")) is Soniox


def test_the_words_come_from_the_meeting_the_names_and_the_file() -> None:
    words = words_of(MEETING, hearing_settings())
    assert words[:2] == ("Asha", "Kafka")
    assert {"Redis", "Postgres", "JWT", brand().agent.name, brand().product.name} <= set(words)


def test_without_a_key_the_meeting_goes_on_without_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", "soniox")
    monkeypatch.delenv("BUILDBERRY_SONIOX_KEY")
    monkeypatch.setattr("buildberry.settings.dotenv_values", lambda path: {})
    told: list[ServiceHealth] = []
    assert type(hearing_for(MEETING, told.append)) is ScriptedHearing
    assert "BUILDBERRY_SONIOX_KEY" in told[0].note
