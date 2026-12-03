"""The dialogue's files fit together."""

import json
import re
from itertools import pairwise

import av
import pytest

from buildberry.brand import brand
from buildberry.commands.make_dialogue import _Pronunciation
from buildberry.hearing.dialogue import FOLDER, VERSIONS, Version, dialogue, lines_of, sound_of, spoken, version_of


@pytest.mark.parametrize("version", VERSIONS)
def test_it_holds_together(version: Version) -> None:
    script = dialogue(version)
    ids = [line.id for line in script.lines]
    cards = {card.name for card in script.answers.cards}
    assert list(spoken(version).times) == ids
    assert all(earlier.end < later.start for earlier, later in pairwise(lines_of(version)))
    named = [line for card in script.answers.cards for line in card.lines]
    named += [call.line for call in script.answers.calls]
    named += [line for against in script.answers.against_a_decision for line in against.lines]
    assert set(named) <= set(ids)
    assert {call.about for call in script.answers.calls} <= cards
    assert {against.card for against in script.answers.against_a_decision} <= cards
    assert version_of(sound_of(version)) == version


def test_the_two_versions_differ_in_what_the_hand_should_do() -> None:
    hands = {
        version: [against.hand for against in dialogue(version).answers.against_a_decision] for version in VERSIONS
    }
    assert hands == {"corrected": ["down"], "not_corrected": ["up"]}
    assert [len(dialogue(version).answers.calls) for version in VERSIONS] == [3, 2]


def test_theres_time_for_the_hand_before_the_sound_ends() -> None:
    quiet = {}
    for version in VERSIONS:
        with av.open(str(sound_of(version))) as file:
            assert file.duration is not None
            quiet[version] = file.duration / 1_000_000 - lines_of(version)[-1].end / 1000
    assert quiet["corrected"] < 3
    assert 30 < quiet["not_corrected"] < 33


@pytest.mark.parametrize("version", VERSIONS)
def test_the_agents_name_is_filled_in(version: Version) -> None:
    script = dialogue(version)
    calls = {call.line for call in script.answers.calls}
    assert {line.id for line in script.lines if brand().agent.name in line.text} == calls
    assert brand().agent.name not in (FOLDER / "dialogue.json").read_text()
    assert "{" not in script.model_dump_json().replace('{"', "").replace("{}", "")


def test_the_voices_get_hindi_words_in_hindi_letters() -> None:
    say = _Pronunciation()
    assert say("Redis nahi, API hi. Next.js?") == "Redis नहीं, A P I ही. next J S?"
    assert not re.search(r"[ऀ-ॿ]", json.dumps([path.read_text() for path in FOLDER.glob("*.json")]))
