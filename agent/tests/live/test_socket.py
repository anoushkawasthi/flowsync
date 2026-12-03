"""Who has the microphone, what time its pieces get, and how the program says that it's doing."""

from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from pydantic import TypeAdapter

from buildberry.bus import Bus
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import SoundHealth
from buildberry.contracts.sound import (
    MICROPHONE_BYTES,
    VOICE_BYTES,
    Play,
    Played,
    PlaySent,
    SoundAck,
    SoundClosed,
    SoundEnd,
    SoundFromProgram,
    SoundHello,
    StopPlaying,
    pack_piece,
    unpack_piece,
)
from buildberry.sound.clock import Piece
from buildberry.sound.socket import Connection, LiveSound, SoundLine, line_of, loudness

FROM_PROGRAM: TypeAdapter[Any] = TypeAdapter(SoundFromProgram)
LOUD = b"\x00\x20" * (MICROPHONE_BYTES // 2)


class Table:
    """A sound line with a clock that the test moves."""

    def __init__(self) -> None:
        self.bus = Bus()
        self.now = 1000.0
        self.line = SoundLine(self.bus, lambda: self.now)
        self.line.on = True
        self.told = self.bus.subscribe(SoundHealth)

    def connect(self, stream: str = "a", take_over: bool = False) -> "Wire":
        wire = Wire(self)
        wire.say(SoundHello(stream=stream, source="page", page=f"page-{stream}", take_over=take_over))
        return wire

    def states(self) -> list[str]:
        """What was published since the last time, without the ones that only change in other ways."""
        states: list[str] = []
        while not self.told._waiting.empty():
            health = self.told._waiting.get_nowait()
            assert health is not None
            if not states or states[-1] != health.state:
                states.append(health.state)
        return states


class Wire:
    def __init__(self, table: Table) -> None:
        self.connection = Connection()
        self._table = table

    def say(self, message: Pattern) -> None:
        self._table.line.read(self.connection, message.model_dump_json(), None)

    def speak(self, *numbers: int, samples: bytes = LOUD) -> None:
        """Send these pieces, all at once."""
        for number in numbers:
            self._table.line.read(self.connection, None, pack_piece(number, samples))

    def talk(self, *numbers: int) -> None:
        """Send these pieces at the moment each is spoken."""
        for number in numbers:
            self._table.now += 0.02
            self.speak(number)

    def lose(self) -> None:
        self._table.line.lost(self.connection)

    def got(self) -> list[Any]:
        got: list[Any] = []
        while not self.connection._waiting.empty():
            message = self.connection._waiting.get_nowait()
            if message is not None:  # None closes the connection
                got.append(FROM_PROGRAM.validate_json(message) if isinstance(message, str) else message)
        return got


@pytest.fixture
async def table() -> Table:
    return Table()


async def times(live: LiveSound) -> list[int]:
    live.end()
    return [piece.at async for piece in live.pieces()]


async def test_one_bus_has_one_line() -> None:
    bus, other = Bus(), Bus()
    assert line_of(bus) is line_of(bus)
    assert line_of(bus) is not line_of(other)


async def test_the_meetings_time_begins_where_the_meeting_does(table: Table) -> None:
    wire = table.connect()
    wire.talk(*range(50))
    live = table.line.begin(0)
    wire.talk(50, 51)
    assert await times(live) == [0, 20]


async def test_sound_that_was_spoken_before_the_connection_was_there_counts(table: Table) -> None:
    live = table.line.begin(0)
    table.connect().speak(*range(5))
    assert await times(live) == [0, 20, 40, 60, 80]


async def test_the_same_microphone_comes_back_and_goes_on(table: Table) -> None:
    live = table.line.begin(0)
    first = table.connect()
    first.talk(0, 1, 2)
    first.lose()
    second = table.connect()
    assert second.got() == [SoundAck(next=3)]
    second.speak(2, 3, 4)
    assert await times(live) == [0, 20, 40, 60, 80]


async def test_a_new_connection_wins_over_one_that_hangs(table: Table) -> None:
    live = table.line.begin(0)
    hangs = table.connect()
    hangs.talk(0)
    new = table.connect()
    hangs.speak(1, 2)
    hangs.lose()
    new.speak(1)
    assert table.line.health().state == "connected"
    assert await times(live) == [0, 20]


async def test_pieces_the_page_no_longer_has_are_a_jump_in_the_time(table: Table) -> None:
    live = table.line.begin(0)
    wire = table.connect()
    wire.talk(0)
    wire.talk(1500)
    assert await times(live) == [0, 30_000]


async def test_after_the_program_was_started_again_the_sound_goes_on_at_its_place(table: Table) -> None:
    live = table.line.begin(60_000)
    wire = table.connect()
    assert wire.got() == [SoundAck(next=0)]
    wire.speak(3000, 3001)
    assert await times(live) == [60_000, 60_020]


async def test_only_one_page_has_the_microphone(table: Table) -> None:
    live = table.line.begin(0)
    first = table.connect("a")
    first.talk(0, 1)
    second = table.connect("b")
    (closed,) = second.got()
    assert (closed.because, second.connection.closed) == ("in_use", True)
    assert table.line.health().microphone == "page-a"

    second = table.connect("b", take_over=True)
    assert second.got() == [SoundAck(next=0)]
    assert first.got()[-1].because == "taken_over"
    assert table.line.health().microphone == "page-b"
    first.speak(2)
    second.talk(0)
    assert await times(live) == [0, 20, 40]


async def test_a_page_that_was_offline_is_told_what_happened(table: Table) -> None:
    table.line.begin(0)
    table.connect("a").lose()
    table.connect("b", take_over=True)
    assert [message.because for message in table.connect("a").got()] == ["taken_over"]
    table.line.meeting_ended()
    assert [message.because for message in table.connect("b").got()] == ["meeting_ended"]
    assert table.connect("c").got() == [SoundAck(next=0)]


async def test_a_microphone_that_stays_away_is_free_for_others(table: Table) -> None:
    table.line.begin(0)
    table.connect("a").lose()
    assert [message.type for message in table.connect("b").got()] == ["sound_closed"]
    table.now += 61
    assert table.line.health().state == "reconnecting"
    assert [message.type for message in table.connect("b").got()] == ["sound_ack"]


async def test_without_a_meeting_a_lost_microphone_is_forgotten(table: Table) -> None:
    table.connect().lose()
    table.now += 61
    table.line.tick()
    assert table.line.health().state == "off"


async def test_closing_it_on_purpose(table: Table) -> None:
    live = table.line.begin(0)
    wire = table.connect("a")
    wire.talk(0)
    wire.say(SoundEnd())
    assert wire.connection.closed
    assert table.line.health() == SoundHealth(state="off", level=0, behind=0, microphone=None)
    table.connect("b").talk(0)
    assert await times(live) == [0, 20]


@pytest.mark.parametrize(
    "send",
    [
        lambda table, wire: wire.speak(0),
        lambda table, wire: wire.say(Played(play="play-1", heard_ms=0, state="stopped")),
        lambda table, wire: table.line.read(wire.connection, "{}", None),
        lambda table, wire: table.line.read(wire.connection, None, b"123"),
    ],
)
async def test_what_isnt_in_the_pattern_is_refused(table: Table, send: Callable[[Table, Wire], None]) -> None:
    wire = Wire(table)
    send(table, wire)
    (closed,) = wire.got()
    assert isinstance(closed, SoundClosed)
    assert (closed.because, wire.connection.closed) == ("not_valid", True)


async def test_a_program_without_the_sound_part_takes_no_microphone(table: Table) -> None:
    table.line.on = False
    (closed,) = table.connect().got()
    assert (closed.because, closed.message) == ("not_valid", "This copy of the program takes no sound.")


async def test_it_says_when_the_line_is_down_and_when_sound_is_late(table: Table) -> None:
    wire = table.connect()
    wire.talk(*range(100))
    table.line.tick()
    assert wire.got()[-1] == SoundAck(next=100)
    health = table.line.health()
    assert (health.state, health.behind, health.microphone) == ("connected", 0, "page-a")
    assert health.level > 0.4

    table.now += 5  # nothing comes, and the connection doesn't say why
    table.line.tick()
    health = table.line.health()
    assert (health.state, health.level) == ("reconnecting", 0)
    assert 4900 < health.behind < 5100
    table.now += 100
    assert table.line.health().behind == 60_000
    table.now -= 100

    wire.speak(100, 101)
    health = table.line.health()
    assert health.state == "catching_up"
    assert 4800 < health.behind < 5000
    wire.speak(*range(102, 350))
    assert table.line.health().state == "connected"
    assert table.states() == ["connected", "reconnecting", "catching_up", "connected"]


async def test_a_laptop_that_was_asleep_isnt_late_forever(table: Table) -> None:
    wire = table.connect()
    wire.talk(*range(100))
    table.now += 600
    wire.talk(*range(100, 150))
    assert table.line.health().state == "catching_up"
    wire.talk(*range(150, 250))
    assert table.line.health().state == "connected"


async def test_the_end_of_a_meeting_waits_for_sound_that_still_comes(table: Table) -> None:
    live = table.line.begin(0)
    wire = table.connect()
    wire.talk(*range(50))
    table.now += 4
    table.line.finish()
    assert not live.ended
    wire.speak(*range(50, 250))
    table.line.tick()
    assert live.ended
    assert len([piece async for piece in live.pieces()]) == 250


async def test_sound_waits_for_a_listener_that_failed(table: Table) -> None:
    live = table.line.begin(0)
    wire = table.connect()
    wire.talk(0)
    reader: AsyncIterator[Piece] = live.pieces()
    assert (await anext(reader)).at == 0
    wire.talk(1, 2)
    assert await times(live) == [20, 40]


async def test_a_play_is_cut_into_pieces(table: Table) -> None:
    wire = table.connect()
    wire.got()
    play = table.line.play("answer-1")
    play.send(b"\1" * (VOICE_BYTES + 100))
    play.send(b"\2" * 100)
    with pytest.raises(RuntimeError):
        table.line.play()
    play.finish()
    play.send(b"\3" * VOICE_BYTES)
    begins, one, two, all_sent = wire.got()
    assert begins == Play(play=play.id, answer="answer-1")
    assert unpack_piece(one, size=VOICE_BYTES) == (0, b"\1" * VOICE_BYTES)
    assert unpack_piece(two, size=VOICE_BYTES) == (1, (b"\1" * 100 + b"\2" * 100).ljust(VOICE_BYTES, b"\0"))
    assert all_sent == PlaySent(play=play.id, pieces=2)

    wire.say(Played(play=play.id, heard_ms=20, state="playing"))
    assert (play.heard_ms, play.state) == (20, "playing")
    wire.say(Played(play=play.id, heard_ms=40, state="finished"))
    assert (await play.done()).heard_ms == 40


async def test_a_stopped_play_sends_no_more(table: Table) -> None:
    wire = table.connect()
    play = table.line.play()
    play.send(b"\1" * VOICE_BYTES)
    play.stop()
    play.send(b"\1" * VOICE_BYTES)
    assert wire.got()[-1] == StopPlaying(play=play.id)
    next_one = table.line.play()
    assert wire.got() == [Play(play=next_one.id, answer=None)]


async def test_a_play_ends_with_the_line_it_was_sent_on(table: Table) -> None:
    wire = table.connect()
    play = table.line.play()
    play.send(b"\1" * VOICE_BYTES * 10)
    wire.say(Played(play=play.id, heard_ms=120, state="playing"))
    wire.lose()
    again = table.connect()
    assert again.got() == [SoundAck(next=0), StopPlaying(play=play.id)]
    again.say(Played(play=play.id, heard_ms=160, state="stopped"))
    assert (await play.done()) == Played(play=play.id, heard_ms=160, state="stopped")

    play = table.line.play()
    table.connect("b", take_over=True)
    assert (await play.done()) == Played(play=play.id, heard_ms=0, state="stopped")


def test_loudness_goes_from_silence_to_as_loud_as_it_gets() -> None:
    assert loudness(bytes(MICROPHONE_BYTES)) == 0
    assert loudness(b"\xff\x7f" * 320) > 0.99
    assert 0.3 < loudness(b"\x00\x02" * 320) < 0.5
