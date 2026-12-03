"""An answer is spoken, stopped, muted or only written, and what's remembered is what was heard."""

from buildberry.claude.pretend import Reply
from buildberry.contracts.events import Ask, Mute, StopSpeaking
from buildberry.contracts.inside import SoundReached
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
    await room.until(lambda: any(room.speaker.sent[play] for play in room.speaker.spoken))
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
    await room.until(lambda: room.speaker.whole.intersection(room.speaker.spoken))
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
    assert timing.understood is not None and timing.answer_sound is not None
    assert timing.understood <= timing.first_words <= timing.answer_sound + 1


async def test_a_conversation_of_two_questions_has_one_chime_in_and_one_out(room: Room) -> None:
    room.speaker.play(await room.ask())
    await room.until(lambda: room.state == "listening")
    room.speaker.play(await room.ask(5, "{agent}, sessions kahan hain?"))
    await room.until(lambda: room.state == "listening")
    assert room.speaker.order == ["in", "answer", "answer"]
    room.bus.publish(SoundReached(at=14_000))
    await room.rest()
    assert room.speaker.order == ["in", "answer", "answer"]
    for at in (17_000, 18_000, 30_000):
        room.bus.publish(SoundReached(at=at))
    await room.until(lambda: len(room.speaker.plays) == 4)
    await room.rest()
    assert room.speaker.order == ["in", "answer", "answer", "out"]


async def test_the_chime_out_comes_right_after_a_stop(room: Room) -> None:
    play = await room.ask()
    room.speaker.play(play, 700)
    room.hear("{agent}, stop.", 5)
    await room.until(lambda: len(room.speaker.plays) == 3)
    await room.rest()
    assert play in room.speaker.stopped
    assert room.speaker.order == ["in", "answer", "out"]


async def test_the_chime_comes_while_the_sentence_goes_on_and_holds_nothing_up(room: Room) -> None:
    room.hear("{agent}, humne login ke sessions", 2, settled=False)
    await room.until(lambda: room.speaker.whole)
    assert room.speaker.order == ["in"]
    assert not room.claude.asked

    # Nobody has heard the chime to its end yet, and the question is taken as a whole and answered.
    room.hear("{agent}, humne login ke sessions ke liye Redis kyun nahi liya?", 2)
    await room.until(lambda: room.answers)
    await room.until(lambda: room.speaker.answer in room.speaker.whole)
    (answer,) = room.answers
    assert answer.question == "humne login ke sessions ke liye Redis kyun nahi liya?"
    assert room.speaker.order == ["in", "answer"]


async def test_nothing_is_spoken_before_the_answer(room: Room) -> None:
    room.claude.replies = [Reply(ANSWER, pause=0.3)]
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.state == "thinking")
    await room.until(lambda: room.speaker.plays)
    assert not room.sarvam.said
    await room.until(lambda: room.answers)
    await room.until(lambda: room.speaker.answer in room.speaker.whole)
    assert room.speaker.order == ["in", "answer"]
    assert "".join(room.sarvam.said).replace(" ", "").startswith("एकextraserver")


async def test_muted_there_are_no_chimes(room: Room) -> None:
    room.bus.publish(Mute(request="r1", on=True))
    await room.rest()
    room.hear("{agent}, Redis kyun reject kiya tha?", 2)
    await room.until(lambda: room.answers)
    room.hear("{agent}, stop.", 5)
    await room.rest()
    assert not room.speaker.plays


async def test_muting_silences_a_chime_and_there_is_none_out(room: Room) -> None:
    room.hear("{agent}, humne login ke", 2, settled=False)
    await room.until(lambda: room.speaker.plays)
    room.bus.publish(Mute(request="r1", on=True))
    await room.until(lambda: room.speaker.stopped == room.speaker.plays)
    room.hear("{agent}, stop.", 2)
    await room.rest()
    assert len(room.speaker.plays) == 1
