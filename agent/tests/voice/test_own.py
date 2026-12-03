"""The agent's own voice in the microphone is never taken for a person's, and people are never taken for the agent."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator

import pytest

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.contracts.events import Line
from buildberry.contracts.sound import MICROPHONE_BYTES
from buildberry.sound.clock import Piece
from buildberry.voice.own import OwnWords, WithoutOwnWords, own_words

from .conftest import Room

NAME = brand().agent.name
ANSWER = "Redis isliye reject hua kyunki ek extra server chalana padta. Abhi Postgres hi final hai."


def line(text: str, start: int = 11_000, end: int = 13_000) -> Line:
    text = text.replace("{agent}", NAME)
    return Line(id="line-1", speaker="speaker-2", text=text, start=start, end=end, settled=True)


@pytest.fixture
def own() -> OwnWords:
    """It speaks from the tenth second to the sixteenth."""
    own = own_words(Bus())
    own.now = 10_000
    stretch = own.begin()
    stretch.say(ANSWER)
    own.now = 16_000
    stretch.end()
    return own


@pytest.mark.parametrize(
    "heard",
    [
        ANSWER,
        "Riddhi, isliye reject hua kyunki ek extra server chalana padta.",
        "Redis liye reject hua",
        "server chalana",
        "Post gres hi final hai",
        "hua kyunki ek extra",
        "Abhi.",
    ],
)
def test_its_own_words_are_taken_out(own: OwnWords, heard: str) -> None:
    left = own.without(line(heard))
    assert left.text == ""
    assert left.speaker is None


@pytest.mark.parametrize(
    "said",
    [
        "{agent}, stop",
        "Ruko.",
        "{agent}",
        "{agent}, ek server",
        "Haan theek hai",
        "Ruk jao",
        "JWT kyun?",
        "Toh ab frontend karte hain",
        "Mujhe lagta hai ki Kabir ko docs likhna chahiye",
        "Nahi yaar, humne Redis ke liye mana kiya tha na?",
    ],
)
def test_what_people_say_meanwhile_stays(own: OwnWords, said: str) -> None:
    assert own.without(line(said)) == line(said)


@pytest.mark.parametrize(
    ("says", "began", "ended", "heard", "start", "end"),
    [
        ("Ek second.", 28_900, 29_500, "Theek.", 28_980, 29_040),
        ("Ek server kam chalana padta.", 29_900, 33_470, "Ek second.", 33_060, 33_360),
        ("Ek second.", 28_900, 29_500, "Ek second.", 30_900, 31_300),
    ],
)
def test_scraps_of_its_voice_are_taken_out(says: str, began: int, ended: int, heard: str, start: int, end: int) -> None:
    own = own_words(Bus())
    own.now = began
    stretch = own.begin()
    stretch.say(says)
    own.now = ended
    stretch.end()
    assert own.without(line(heard, start, end)).text == ""


def test_what_stops_it_gets_through_even_if_it_says_that_itself() -> None:
    own = own_words(Bus())
    own.begin().say(f"Ruko bolo, ya {NAME} bolo.")
    for text in ("Ruko.", "{agent}", "{agent}, ruko"):
        assert own.without(line(text)) == line(text)


def test_short_lines_after_it_spoke_are_peoples(own: OwnWords) -> None:
    for text in ("Theek hai", "Haan", "JWT kyun?"):
        assert own.without(line(text, 16_900, 17_400)).text == text
    assert own.without(line("Postgres final", 19_000, 19_500)).text == "Postgres final"


def test_only_its_own_words_go_from_a_line_with_both(own: OwnWords) -> None:
    assert own.without(line("ek extra server chalana padta. {agent}, stop")).text == f"{NAME}, stop"


@pytest.mark.parametrize(
    ("heard", "people"),
    [
        ("{agent}, ek", "{agent},"),
        ("{agent}, ek mean", "{agent},"),
        ("{agent}, ek minute, law", "{agent},"),
        ("{agent}, ek minute.", "{agent},"),
        ("{agent}, ek minute ruko", "{agent}, ek minute ruko"),
    ],
)
def test_its_words_at_the_end_of_a_line_that_was_open_are_taken_out(heard: str, people: str) -> None:
    own = own_words(Bus())
    own.now = 12_500
    assert own.without(line("{agent},", 11_000, 11_400)).text == f"{NAME},"
    own.begin().say("Ek minute.")
    own.now = 14_000
    assert own.without(line(heard, 11_000, 13_500)).text == people.replace("{agent}", NAME)


def test_a_word_that_was_cut_off_is_its_own() -> None:
    own = own_words(Bus())
    own.now = 10_000
    stretch = own.begin()
    stretch.say("Riders driver ko seedha UPI se pay karenge, app sirf QR code dikhata hai.")
    own.now = 12_000
    stretch.end()
    assert own.without(line("UPI se pe kar.", 11_300, 12_000)).text == ""


def test_the_same_words_before_and_after_are_peoples(own: OwnWords) -> None:
    for start, end in ((8_000, 9_500), (17_000, 19_000)):
        assert own.without(line("Abhi Postgres hi final hai", start, end)).text


async def test_it_goes_by_the_sound_that_has_come() -> None:
    own = OwnWords()
    spoke = asyncio.Event()

    class Pretend:
        fastest = 1.0

        async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
            async for piece in pieces:
                if piece.end == 10_000:
                    own.begin().say(ANSWER)
                    spoke.set()
                if piece.end in (5_000, 12_000):
                    yield line("Redis isliye reject hua", piece.end - 1000, piece.end)

    async def pieces() -> AsyncIterator[Piece]:
        for at in range(0, 12_000, 20):
            yield Piece(at, bytes(MICROPHONE_BYTES))

    heard = [one.text async for one in WithoutOwnWords(Pretend(), own).hear(pieces())]
    assert spoke.is_set()
    assert heard == ["Redis isliye reject hua", ""]


async def test_an_answer_is_known_as_its_own(room: Room) -> None:
    await room.ask()
    room.own.now = 3000
    assert room.own.without(line("Ek extra server chalana padta", 2500, 3000)).text == ""
