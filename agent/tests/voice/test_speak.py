"""An answer is spoken, stopped, muted or only written, and what's remembered is what was heard."""

from itertools import pairwise

from buildberry.claude.pretend import Reply
from buildberry.contracts.events import Ask, Mute, StopSpeaking
from buildberry.voice import timings

from .conftest import ANSWER, POSTGRES, WHOLE, PretendSarvam, Room


async def test_an_answer_is_spoken_and_remembered(room: Room) -> None:
    play = await room.ask()
    assert room.state == "speaking"
    assert room.answers[-1].voice == "speaking"
    assert "".join(room.sarvam.said).replace(" ", "").startswith("एकextraserver")
    room.speaker.play(play)
    await room.until(lambda: room.state == "listening")
    assert room.answers[-1].text == WHOLE
    assert (room.answers[-1].voice, room.answers[-1].said) == ("finished", WHOLE)


async def test_it_begins_before_the_answer_is_written(room: Room) -> None:
    room.claude.replies = [Reply(ANSWER, pause=0.4)]
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.speaker.plays and room.speaker.sent[room.speaker.plays[-1]] > 0)
    assert not room.answers


async def test_it_stops_at_once_for_its_name_and_stop(room: Room) -> None:
    play = await room.ask()
    room.speaker.play(play, 700)
    room.hear("{agent}, stop", 5, "speaker-2", settled=False)
    await room.until(lambda: play in room.speaker.stopped)
    await room.until(lambda: room.state == "listening")
    answer = room.answers[-1]
    assert answer.voice == "cut_off"
    assert answer.said and WHOLE.startswith(answer.said) and len(answer.said) < 50


async def test_ordinary_talk_doesnt_stop_it(room: Room) -> None:
    play = await room.ask()
    for at, text in enumerate(
        ("Haan", "Haan, theek hai, sahi baat hai", "Stop the server", "Toh frontend karte hain"), 5
    ):
        room.hear(text, at, "speaker-2")
    await room.rest()
    assert not room.speaker.stopped
    room.speaker.play(play)
    await room.until(lambda: room.answers[-1].voice == "finished")


async def test_the_button_stops_it(room: Room) -> None:
    play = await room.ask()
    room.bus.publish(StopSpeaking(request="r1"))
    await room.until(lambda: play in room.speaker.stopped)
    await room.until(lambda: room.answers[-1].voice == "cut_off")
    assert room.answers[-1].said == ""


async def test_the_next_answer_comes_after_a_stop(room: Room) -> None:
    first = await room.ask()
    room.claude.replies = [Reply((f"records: {POSTGRES}\n", "Postgres mein."))]
    second = await room.ask(6, "{agent}, sessions kahan hain?")
    assert first in room.speaker.stopped and second != first
    room.speaker.play(second)
    await room.until(lambda: room.answers[-1].voice == "finished")
    assert [answer.voice for answer in room.answers] == ["cut_off", "finished"]
    await room.until(lambda: room.state == "listening")


async def test_muted_it_only_writes(room: Room) -> None:
    room.bus.publish(Mute(request="r1", on=True))
    await room.rest()
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.answers)
    await room.rest()
    assert (room.answers[-1].text, room.answers[-1].voice) == (WHOLE, "off")
    assert not room.speaker.plays and not room.sarvam.said
    assert room.state == "muted"


async def test_muting_silences_it(room: Room) -> None:
    play = await room.ask()
    room.bus.publish(Mute(request="r1", on=True))
    await room.until(lambda: play in room.speaker.stopped)
    await room.until(lambda: room.state == "muted")


async def test_without_a_speaker_it_only_writes(room: Room) -> None:
    room.speaker.lose()
    room.bus.publish(Ask(request="r1", text="Redis kyun reject kiya tha?"))
    await room.until(lambda: room.answers)
    await room.rest()
    assert room.answers[-1].voice == "off"
    assert not room.sarvam.said
    assert room.state == "listening"


async def test_if_the_service_fails_the_answer_is_still_on_the_board(room: Room) -> None:
    room.sarvam.refuses = True
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.answers)
    await room.until(lambda: not room.health._waiting.empty())
    assert (await anext(room.health)).state == "down"
    await room.until(lambda: room.speaker.answer in room.speaker.whole)
    room.speaker.play(room.speaker.answer)
    await room.until(lambda: room.state == "listening")
    assert (room.answers[-1].text, room.answers[-1].voice) == (WHOLE, "off")


async def test_one_drop_before_the_first_sound_isnt_heard(room: Room, sarvam: PretendSarvam) -> None:
    sarvam.breaks = 1
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.speaker.plays and room.speaker.answer in room.speaker.whole)
    room.speaker.play(room.speaker.answer)
    await room.until(lambda: room.answers[-1].voice == "finished")


async def test_the_times_of_an_answer_are_kept(room: Room) -> None:
    play = await room.ask()
    assert not list(timings.read())
    room.speaker.play(play, 20)
    await room.until(lambda: list(timings.read()))
    (timing,) = timings.read()
    assert timing.answer == room.answers[-1].id
    assert not timing.typed
    assert timing.understood is not None and timing.first_sound is not None and timing.answer_sound is not None
    assert timing.understood <= timing.first_words <= timing.answer_sound + 1


async def test_it_says_one_second_and_never_the_same_twice(slow_room: Room) -> None:
    room = slow_room
    said = []
    for at in (2, 20, 40, 60):
        room.claude.replies = [Reply(ANSWER, pause=0.2)]
        before = len(room.speaker.clips)
        room.hear("{agent}, Redis kyun reject kiya tha?", at)
        await room.until(lambda before=before: len(room.speaker.clips) > before)
        assert room.state == "thinking"
        clip = room.speaker.clips[-1]
        await room.until(lambda clip=clip: clip in room.speaker.whole)
        said.append(room.speaker.sent[clip])
        room.speaker.play(clip)
        await room.until(lambda: len(room.answers) == len(said))
        await room.until(lambda: room.speaker.answer in room.speaker.whole)
        room.speaker.play(room.speaker.answer)
        await room.until(lambda: room.state == "listening")
    assert len(set(said)) == 2
    assert all(one != other for one, other in pairwise(said))
    assert not any("second" in text for text in room.sarvam.said), "the clips are made once"


async def test_no_one_second_when_the_answer_is_there(room: Room) -> None:
    await room.clips.make(room.speech.say)
    await room.ask()
    assert not room.speaker.clips


async def test_it_says_one_second_for_a_question_that_stopped_it(slow_room: Room) -> None:
    room = slow_room
    play = await room.ask()
    room.claude.replies = [Reply(ANSWER, pause=0.3)]
    before = len(room.speaker.clips)
    room.hear("{agent}, sessions kahan hain?", 6)
    await room.until(lambda: len(room.speaker.clips) > before)
    assert play in room.speaker.stopped
