"""Both services: live text on the meeting's clock, also when the connection is cut."""

import json
from collections.abc import Iterable

import pytest
from websockets.asyncio.server import ServerConnection

from buildberry.contracts.events import Line
from buildberry.hearing import service
from buildberry.hearing.sarvam import Sarvam
from buildberry.hearing.service import LiveService
from buildberry.hearing.soniox import Soniox

from .conftest import SarvamStandIn, SonioxStandIn, StandIn, Word, listening, pieces, settled

KINDS: list[tuple[type[LiveService], type[StandIn]]] = [(Soniox, SonioxStandIn), (Sarvam, SarvamStandIn)]
both = pytest.mark.parametrize(("kind", "stand_in"), KINDS, ids=["soniox", "sarvam"])

SAID = [
    Word(" सेशन्स Postgres में।", 400, 1200, "1"),
    Word(" Redis नहीं।", 2000, 2600, "2"),
    Word(" ठीक है, फाइनल।", 4000, 4800, "1"),
]
SHOWN = [(400, 1200, "Sessions Postgres mein."), (2000, 2600, "Redis nahi."), (4000, 4800, "Theek hai, final.")]


def each_line_holds_together(lines: Iterable[Line]) -> None:
    """Nothing comes after a line is settled, and every line gets there."""
    done: set[str] = set()
    for line in lines:
        assert line.id not in done
        if line.settled:
            done.add(line.id)
    assert {line.id for line in lines} == done


@both
async def test_sound_becomes_live_text(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    there = stand_in(SAID)
    async with listening(kind, there.talk) as listener:
        lines = await listener.hear(pieces((0, 6000)))
    assert settled(lines) == SHOWN
    each_line_holds_together(lines)
    assert any(not line.settled for line in lines)
    assert there.heard == [piece.at for piece in pieces((0, 6000))]


@both
async def test_times_jump_with_the_meeting(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    """What was lost or paused isn't sent, and the times after it are still the meeting's."""
    async with listening(kind, stand_in(SAID).talk) as listener:
        lines = await listener.hear(pieces((0, 1500), (1900, 3000), (3800, 6000)))
    assert settled(lines) == SHOWN


@both
@pytest.mark.parametrize("cut_at", [[1000], [2300], [100, 1300, 4400], [5900]])
async def test_a_cut_connection_comes_back(kind: type[LiveService], stand_in: type[StandIn], cut_at: list[int]) -> None:
    there = stand_in(SAID, cut_at=list(cut_at))
    async with listening(kind, there.talk) as listener:
        lines = await listener.hear(pieces((0, 6000)))
    assert there.cut_at == []
    assert settled(lines) == SHOWN
    each_line_holds_together(lines)
    assert set(there.heard) == {piece.at for piece in pieces((0, 6000))}
    states = [health.state for health in listener.health]
    assert "down" in states and states[-1] == "ok"


@both
async def test_a_pause_settles_the_last_line(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    said = [Word(" ठीक है।", 400, 1000), Word(" फाइनल।", 5200, 5800)]
    async with listening(kind, stand_in(said).talk) as listener:
        lines = await listener.hear(pieces((0, 1000), (5000, 6000)), pause_before=5000)
    assert settled(lines) == [(400, 1000, "Theek hai."), (5200, 5800, "Final.")]
    assert [line.text for line in lines].index("Final.") > next(n for n, line in enumerate(lines) if line.settled)


@both
async def test_two_meetings_share_no_ids(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    ids = []
    for _ in range(2):
        async with listening(kind, stand_in(SAID).talk) as listener:
            lines = await listener.hear(pieces((0, 6000)))
            ids.append({line.id for line in lines} | {line.speaker for line in lines} - {None})
    assert not ids[0] & ids[1]


@both
async def test_silence_gives_no_lines(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    async with listening(kind, stand_in([]).talk) as listener:
        assert await listener.hear(pieces((0, 2000))) == []
        assert await listener.hear([]) == []


@both
async def test_a_service_that_never_answers_does_not_hold_up_the_end(
    kind: type[LiveService], stand_in: type[StandIn], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "GIVES_UP_AFTER", 0.2)

    async def hang_up(socket: ServerConnection) -> None:
        await socket.close(1011)

    async with listening(kind, hang_up) as listener:
        assert await listener.hear(pieces((0, 2000))) == []
    assert listener.health[-1].state == "down"
    assert listener.health[-1].note


async def test_a_refused_key_is_said_in_plain_words(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "GIVES_UP_AFTER", 0.2)
    refused = '{"error_code": 401, "error_type": "unauthenticated", "error_message": "Incorrect API key."}'

    async def refuse(socket: ServerConnection) -> None:
        await socket.send(refused)

    async with listening(Soniox, refuse) as listener:
        assert await listener.hear(pieces((0, 1000))) == []
    assert "Incorrect API key" in listener.health[-1].note


async def test_soniox_tells_voices_apart_and_keeps_them_after_a_cut() -> None:
    there = SonioxStandIn(SAID, cut_at=[2300])
    async with listening(Soniox, there.talk) as listener:
        lines = await listener.hear(pieces((0, 6000)))
    first, second, third = [line.speaker for line in lines if line.settled]
    assert first == third != second
    assert there.streams == 1
    assert there.asked[1]["type"] == "reconnect"


async def test_soniox_starts_again_when_a_stream_cannot_go_on() -> None:
    """The new stream numbers the voices anew, so their IDs are new too."""
    there = SonioxStandIn(SAID, cut_at=[3000], forgets=True)
    async with listening(Soniox, there.talk) as listener:
        lines = await listener.hear(pieces((0, 6000)))
    assert settled(lines) == SHOWN
    each_line_holds_together(lines)
    assert there.streams == 2
    first, second, third = [line.speaker for line in lines if line.settled]
    assert len({first, second, third}) == 3


async def test_soniox_gives_a_line_to_each_voice_without_a_pause() -> None:
    said = [Word(" REST", 400, 800, "1"), Word(" final?", 800, 1200, "2")]
    async with listening(Soniox, SonioxStandIn(said).talk) as listener:
        lines = await listener.hear(pieces((0, 3000)))
    assert settled(lines) == [(400, 800, "REST"), (800, 1200, "final?")]


async def test_one_word_alone_is_no_new_voice() -> None:
    said = [Word(" REST", 400, 800, "1"), Word(" final?", 800, 1200, "1"), Word(" Nova?", 2500, 2900, "2")]
    said += [Word(" Haan.", 5000, 5400, "1")]
    async with listening(Soniox, SonioxStandIn(said).talk) as listener:
        lines = await listener.hear(pieces((0, 8000)))
    first, name, last = [line.speaker for line in lines if line.settled]
    assert name is None
    assert first == last is not None


async def test_a_mark_without_a_word_is_no_line() -> None:
    said = [Word(" .", 400, 460, "2"), Word(" Theek hai.", 1500, 2100, "1")]
    async with listening(Soniox, SonioxStandIn(said).talk) as listener:
        lines = await listener.hear(pieces((0, 4000)))
    assert {line.text for line in lines} == {"Theek hai."}
    each_line_holds_together(lines)


async def test_soniox_ends_a_long_line_with_its_sentence() -> None:
    said = [Word(f" बात {number},", at, at + 400) for number, at in enumerate(range(0, 16_000, 1000))]
    said += [Word(" ठीक!", 16_000, 16_400), Word(" फाइनल।", 16_600, 17_000)]
    async with listening(Soniox, SonioxStandIn(said).talk) as listener:
        lines = await listener.hear(pieces((0, 19_000)))
    assert [(start, end) for start, end, _ in settled(lines)] == [(0, 16_400), (16_600, 17_000)]


@both
async def test_the_special_words_are_sent(kind: type[LiveService], stand_in: type[StandIn]) -> None:
    there = stand_in([])
    async with listening(kind, there.talk, words=("Postgres", "Meera")) as listener:
        await listener.hear(pieces((0, 200)))
    assert "Postgres" in str(there.asked[0])
    assert "Meera" in str(there.asked[0])


async def test_soniox_says_when_it_is_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Such as after a lost line, when a minute of sound comes at once."""
    monkeypatch.setattr(service, "LATE", 500)

    class Slow(SonioxStandIn):
        def answer(self, *, final: bool, finished: bool = False) -> str:
            answer = json.loads(super().answer(final=final, finished=finished))
            answer["total_audio_proc_ms"] = 0 if len(self.got) < 100 else len(self.got) * 20
            return json.dumps(answer)

    async with listening(Soniox, Slow(SAID).talk) as listener:
        assert settled(await listener.hear(pieces((0, 6000)))) == SHOWN
    assert [health.state for health in listener.health] == ["ok", "slow", "ok"]
