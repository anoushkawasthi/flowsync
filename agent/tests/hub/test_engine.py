"""What the hub does with what pages ask for and other parts publish."""

import asyncio
from typing import TYPE_CHECKING, Any, Literal

import pytest

from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    AnswerFinal,
    AnswerGiven,
    AnswerSuggestion,
    Ask,
    CallOnHand,
    DismissHand,
    EndMeeting,
    FinalQuestion,
    FinalQuestionAnswered,
    FinalQuestionAsked,
    Gap,
    Hand,
    HandDown,
    HandUp,
    Heard,
    Mute,
    NameSpeaker,
    PauseListening,
    ServiceHealth,
    SoundHealth,
    SoundLost,
    Speaker,
    Speakers,
    StartMeeting,
    StepMade,
    StepRequest,
    UndoRequest,
)
from buildberry.contracts.inside import MeetingEnded, MeetingStarted, RecordSaved, RecordWritten, SoundReached
from buildberry.contracts.steps import AddCard, Author, CardChanges, ChangeCard, LinkCards, Place, Undo, Withdraw
from buildberry.hub import engine as engine_module
from buildberry.hub.store import StoreInUse

if TYPE_CHECKING:
    from .conftest import Hub, OpenPage, StartHub


def change(card: str = "card-a", **changes: Any) -> ChangeCard:
    return ChangeCard(card=card, changes=CardChanges(**changes))


def add(name: str, **values: Any) -> AddCard:
    return AddCard(card=f"card-{name}", kind=values.pop("kind", "idea"), text=name.upper(), **values)


def record(name: str = "old", **shared: Any) -> DecisionRecord:
    values = {"title": "T", "choice": "C.", "why": "", "status": "final", "decided_at": "2026-11-30T15:00:00+05:30"}
    return DecisionRecord.model_validate({"shared": {"id": f"decision-{name}", "meeting_id": None, **values, **shared}})


# Steps


async def test_a_persons_steps_reach_every_page(hub: "Hub", page: "OpenPage") -> None:
    other = hub.open_page()
    await hub.ask(page, StepRequest, by="Asha", actions=(add("b"), change("card-b", parent="card-a")))
    other.catch_up()
    assert other.shown == page.shown
    assert other.shown["cards"]["card-b"]["parent"] == "card-a"
    steps = [event["step"] for event in other.got if event["type"] == "step"]
    assert [(step["number"], step["author"]["name"], step["lines"]) for step in steps] == [
        (2, "Asha", []),
        (3, "Asha", []),
    ]


async def test_all_steps_of_a_request_are_made_or_none(hub: "Hub", page: "OpenPage") -> None:
    other = hub.open_page()
    request = await hub.ask(page, StepRequest, actions=(add("b"), change("card-x", text="X")))
    assert [(refused.request, refused.because) for refused in page.refusals] == [(request, "not_found")]
    assert "card-b" not in page.shown["cards"]
    assert other.refusals == []
    assert other.shown == page.shown
    assert hub.engine.snapshot().board.last_step == 1


@pytest.mark.parametrize(
    ("wrong", "lines"),
    [
        (change("card-x", text="X"), ()),
        (add("b", record="decision-x"), ()),
        (change(record="decision-x"), ()),
        (Withdraw(target="link-x", why="No"), ()),
        (Undo(step=9), ()),
        (add("b"), ("line-x",)),
    ],
)
async def test_a_part_that_names_what_is_not_there_is_refused_and_logged(
    hub: "Hub", page: "OpenPage", caplog: pytest.LogCaptureFixture, wrong: Any, lines: tuple[str, ...]
) -> None:
    await hub.propose(add("c"), wrong, lines=lines)
    page.catch_up()
    assert "refused StepsProposed" in caplog.text
    assert page.types() == ["hello", "snapshot"]
    await hub.propose(add("c"))
    page.catch_up()
    assert page.shown["last_step"] == 2


async def test_a_card_needs_lines_that_are_settled(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(2, settled=False)
    await hub.propose(add("b"), lines=("line-2",))
    await hub.hear(2)
    await hub.propose(add("c"), lines=("line-2",))
    page.catch_up()
    assert set(page.shown["cards"]) == {"card-a", "card-c"}


async def test_undo(hub: "Hub", page: "OpenPage") -> None:
    await hub.ask(page, StepRequest, actions=(change(text="A2"),))
    await hub.ask(page, UndoRequest, by="Asha", step=2)
    assert page.shown["cards"]["card-a"]["text"] == "A"
    await hub.ask(page, UndoRequest, step=2)
    assert page.refusals[0].because == "changed_since"
    await hub.ask(page, UndoRequest, step=3)
    assert page.shown["cards"]["card-a"]["text"] == "A2"


async def test_a_card_moved_by_hand_in_a_silence_gets_the_time_of_the_silence(hub: "Hub", page: "OpenPage") -> None:
    await hub.publish(SoundReached(at=60_000))
    await hub.ask(page, StepRequest, actions=(change(place=Place(x=1, y=2)),))
    assert (page.got[-1]["at"], page.got[-1]["step"]["at"]) == (60_000, 60_000)


async def test_the_clock_never_goes_back(hub: "Hub", page: "OpenPage") -> None:
    await hub.publish(SoundReached(at=60_000), SoundReached(at=59_000), SoundReached(at=60_000))
    await hub.hear(50)
    await hub.ask(page, StepRequest, actions=(add("b"),))
    assert page.got[-1]["step"]["at"] == 60_000


async def test_without_sound_messages_the_clock_follows_the_talk(hub: "Hub", page: "OpenPage") -> None:
    await hub.ask(page, StepRequest, actions=(add("b"),))
    assert page.got[-1]["step"]["at"] == 1950
    await hub.hear(5)
    await hub.ask(page, StepRequest, actions=(add("c"),))
    assert page.got[-1]["step"]["at"] == 5950


# Locked cards and suggestions


@pytest.fixture
async def suggested(hub: "Hub", page: "OpenPage") -> "Hub":
    """The agent wants to change a card that a person has edited."""
    await hub.ask(page, StepRequest, actions=(change(text="A, as a person wrote it"),))
    await hub.hear(2)
    await hub.propose(change(owner="Kabir"), add("b"), lines=("line-2",))
    page.catch_up()
    return hub


async def test_a_step_on_a_locked_card_becomes_a_suggestion(suggested: "Hub", page: "OpenPage") -> None:
    assert page.shown["cards"]["card-a"]["owner"] is None
    assert "card-b" in page.shown["cards"]
    (suggestion,) = page.shown["suggestions"].values()
    assert (suggestion["action"]["changes"], suggestion["lines"]) == ({"owner": "Kabir"}, ["line-2"])
    await suggested.propose(change(owner="Kabir"))
    page.catch_up()
    assert len(page.shown["suggestions"]) == 1


async def test_taking_a_suggestion(suggested: "Hub", page: "OpenPage") -> None:
    await suggested.ask(page, AnswerSuggestion, by="Asha", suggestion="suggestion-1", take=True)
    assert page.shown["cards"]["card-a"]["owner"] == "Kabir"
    assert page.shown["suggestions"] == {}
    step = [event["step"] for event in page.got if event["type"] == "step"][-1]
    assert (step["author"], step["lines"]) == ({"kind": "person", "name": "Asha"}, ["line-2"])
    await suggested.ask(page, AnswerSuggestion, suggestion="suggestion-1", take=True)
    await suggested.ask(page, AnswerSuggestion, suggestion="suggestion-9", take=True)
    assert [refused.because for refused in page.refusals] == ["changed_since", "not_found"]


async def test_letting_a_suggestion_go(suggested: "Hub", page: "OpenPage") -> None:
    await suggested.ask(page, AnswerSuggestion, suggestion="suggestion-1", take=False)
    assert page.shown["suggestions"] == {}
    assert page.shown["cards"]["card-a"]["owner"] is None


async def test_a_suggestion_nobody_could_take_is_refused(suggested: "Hub", page: "OpenPage") -> None:
    await suggested.propose(change(parent="card-x"))
    page.catch_up()
    assert len(page.shown["suggestions"]) == 1


# Final, or just an idea?


@pytest.fixture
async def asked(hub: "Hub", page: "OpenPage") -> "Hub":
    await hub.hear(2)
    question = FinalQuestion(id="question-1", card="card-a", text="A?", lines=("line-1", "line-2"))
    await hub.publish(FinalQuestionAsked(at=None, question=question))
    page.catch_up()
    assert page.got[-1]["at"] == 2950
    await hub.said()
    return hub


@pytest.mark.parametrize(
    ("answer", "kind", "withdrawn"),
    [("final", "decision", None), ("idea", "idea", None), ("not_a_decision", "idea", "Not a decision")],
)
async def test_answering_a_final_question(
    asked: "Hub", page: "OpenPage", answer: Any, kind: str, withdrawn: str | None
) -> None:
    await asked.ask(page, AnswerFinal, by="Asha", question="question-1", answer=answer)
    card = page.shown["cards"]["card-a"]
    assert (card["kind"], card["withdrawn"], page.shown["questions"]) == (kind, withdrawn, {})
    steps = [message.step for message in await asked.said(StepMade)]
    assert [(step.author.name, step.lines) for step in steps] == ([] if answer == "idea" else [("Asha", ("line-2",))])
    await asked.ask(page, AnswerFinal, question="question-1", answer="final")
    assert page.refusals[0].because == "not_found"


@pytest.mark.parametrize(
    ("action", "answer"), [(change(kind="decision"), "final"), (Withdraw(target="card-a", why="No"), None)]
)
async def test_a_question_closes_with_its_card(asked: "Hub", page: "OpenPage", action: Any, answer: str | None) -> None:
    await asked.ask(page, StepRequest, actions=(action,))
    assert page.shown["questions"] == {}
    assert [message.answer for message in await asked.said(FinalQuestionAnswered)] == [answer]


async def test_a_question_about_nothing_is_refused(hub: "Hub", page: "OpenPage") -> None:
    await hub.propose(add("q", kind="question"))
    for card, line in (("card-x", "line-1"), ("card-q", "line-1"), ("card-a", "line-x")):
        question = FinalQuestion(id="question-1", card=card, text="?", lines=(line,))
        await hub.publish(FinalQuestionAsked(at=None, question=question))
    page.catch_up()
    assert page.shown["questions"] == {}


# Requests


async def test_a_repeated_request_is_carried_out_once(hub: "Hub", page: "OpenPage", start_hub: "StartHub") -> None:
    request = StepRequest(request="same", actions=(add("b"),))
    wrong = StepRequest(request="same-wrong", actions=(change("card-x", text="X"),))
    for _ in range(2):
        await hub.send(page, request)
        await hub.send(page, wrong)
    assert page.shown["last_step"] == 2
    assert [refused.because for refused in page.refusals] == ["not_found", "not_found"]

    await hub.stop()
    again = start_hub()
    page = again.open_page()
    await again.send(page, request)
    await again.send(page, wrong)
    assert page.shown["last_step"] == 2
    assert [refused.request for refused in page.refusals] == ["same-wrong"]


async def test_a_repeated_question_is_passed_on_once(hub: "Hub", page: "OpenPage") -> None:
    await hub.said()
    for _ in range(2):
        await hub.send(page, Ask(request="same", text="Why?"))
    assert await hub.said(Ask) == [Ask(request="same", text="Why?")]


async def test_the_parts_hear_of_a_request_before_what_comes_of_it(hub: "Hub", page: "OpenPage") -> None:
    await hub.said()
    await hub.ask(page, StepRequest, actions=(add("b"),))
    await hub.ask(page, StepRequest, actions=(change("card-x", text="X"),))
    assert [type(message) for message in await hub.said()] == [StepRequest, StepMade]


async def test_what_is_not_a_request(hub: "Hub", page: "OpenPage") -> None:
    for text in ("", "{", "[]", '{"type": "undo"}', '{"type": "dance", "request": "r-1"}', '{"request": 7}'):
        hub.engine.read(page.page, text)
    assert [(refused.request, refused.because) for refused in page.refusals] == [("r-1", "not_valid")]


async def test_only_what_is_switched_on(start_hub: "StartHub") -> None:
    hub = start_hub(("table",))
    page = hub.open_page()
    assert page.got[0]["features"] == ["table"]
    await hub.ask(page, StepRequest, actions=(add("b"),))
    await hub.ask(page, StartMeeting, mode="meet", title="T", everyone_agreed=True)
    await hub.start(page)
    await hub.ask(page, StartMeeting, mode="table", title="T", everyone_agreed=True)
    await hub.ask(page, Ask, text="Why?")
    await hub.ask(page, Mute, on=True)
    assert [refused.because for refused in page.refusals] == ["not_now"] * 5
    assert page.shown["agent"] == "listening"


async def test_google_meet_is_there_only_while_the_room_is(start_hub: "StartHub") -> None:
    hub = start_hub(("table", "meet"))
    page = hub.open_page()

    async def room(state: Literal["ok", "slow", "down", "off"]) -> list[str]:
        await hub.publish(ServiceHealth(name="room", label="Meeting room", state=state, note=""))
        page.catch_up()
        return [event["features"] for event in page.got if event["type"] == "hello"][-1]

    assert page.got[0]["features"] == ["table"]
    assert await room("ok") == ["table", "meet"]
    assert await room("slow") == ["table", "meet"]
    assert await room("down") == ["table"]
    assert len([event for event in page.got if event["type"] == "hello"]) == 3
    await hub.ask(page, StartMeeting, mode="meet", title="T", everyone_agreed=True)
    assert [refused.because for refused in page.refusals] == ["not_now"]
    await room("ok")
    await hub.ask(page, StartMeeting, mode="meet", title="T", everyone_agreed=True)
    assert page.shown["meeting"]["mode"] == "meet"


# The meeting


async def test_two_meetings_on_one_day_have_their_own_names(hub: "Hub", page: "OpenPage") -> None:
    first = page.shown["meeting"]["id"]
    await hub.ask(page, EndMeeting)
    await hub.start(page)
    assert page.shown["meeting"]["id"] == f"{first}-2"
    assert page.shown["cards"] == {}
    assert [meeting.id for meeting in hub.engine.meetings()] == [f"{first}-2", first]
    earlier = hub.engine.meeting(first)
    assert earlier is not None and earlier.board.last_step == 1
    assert hub.engine.meeting("meeting-x") is None


async def test_a_meeting_ends_after_its_last_words(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(2, "Bas", settled=False)
    await hub.said()
    await hub.ask(page, EndMeeting)
    assert page.shown["meeting"]["length"] is None
    await hub.hear(2, "Bas, ho gaya")
    page.catch_up()
    assert (page.shown["meeting"]["length"], page.shown["agent"]) == (2950, "not_listening")
    kinds = [type(message) for message in await hub.said(EndMeeting, Heard, MeetingEnded)]
    assert kinds == [EndMeeting, Heard, MeetingEnded]


async def test_a_meeting_ends_even_if_its_last_words_never_settle(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(2, "Bas", settled=False)
    await hub.ask(page, EndMeeting)
    await hub.ask(page, EndMeeting)
    assert len(page.refusals) == 1
    async with asyncio.timeout(5):
        await anext(message async for message in hub.heard if isinstance(message, MeetingEnded))
    page.catch_up()
    assert page.shown["lines"]["line-2"]["settled"]
    assert page.shown["meeting"]["length"] == 2950


async def test_the_board_still_works_after_the_meeting(hub: "Hub", page: "OpenPage") -> None:
    await hub.ask(page, EndMeeting)
    await hub.ask(page, StepRequest, actions=(add("b"),))
    await hub.propose(add("c"), lines=("line-1",))
    page.catch_up()
    assert set(page.shown["cards"]) == {"card-a", "card-b", "card-c"}
    await hub.publish(SoundReached(at=90_000), AgentChanged(at=None, state="speaking"))
    await hub.ask(page, EndMeeting)
    await hub.ask(page, PauseListening, on=True)
    assert len(page.refusals) == 2
    assert (page.shown["agent"], page.shown["meeting"]["length"]) == ("not_listening", 1950)


async def test_a_part_can_ask_as_a_page_does(hub: "Hub", page: "OpenPage") -> None:
    """Such as the recording, when it has come to its end."""
    await hub.publish(EndMeeting(request="from-the-recording"))
    page.catch_up()
    assert page.shown["meeting"]["length"] == 1950


async def test_pausing_and_muting(hub: "Hub", page: "OpenPage") -> None:
    async def say(state: Any) -> str:
        await hub.publish(AgentChanged(at=None, state=state))
        page.catch_up()
        return str(page.shown["agent"])

    await hub.ask(page, Mute, on=True)
    assert page.shown["agent"] == "muted"
    assert [await say("thinking"), await say("listening")] == ["thinking", "muted"]
    await hub.ask(page, PauseListening, on=True)
    assert page.shown["agent"] == "not_listening"
    await hub.ask(page, PauseListening, on=False)
    assert page.shown["agent"] == "muted"
    await hub.ask(page, Mute, on=False)
    assert page.shown["agent"] == "listening"


# Voices


async def test_a_name_that_a_person_gave_stays(hub: "Hub", page: "OpenPage") -> None:
    def speakers(*names: str | None) -> Speakers:
        voices = tuple(Speaker(id=f"speaker-{number}", name=name) for number, name in enumerate(names, start=1))
        return Speakers(at=None, speakers=voices)

    await hub.publish(speakers(None, "Kabir"))
    await hub.ask(page, NameSpeaker, speaker="speaker-1", name="Asha")
    await hub.said()
    await hub.publish(speakers("Meera", None, None))
    page.catch_up()
    assert [voice["name"] for voice in page.shown["speakers"].values()] == ["Asha", "Kabir", None]
    assert (await hub.said(Speakers))[-1].speakers[0].name == "Asha"
    await hub.ask(page, NameSpeaker, speaker="speaker-9", name="Asha")
    assert page.refusals[0].because == "not_found"


async def test_naming_one_line_when_voices_cannot_be_told_apart(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(2, settled=False)
    await hub.ask(page, NameSpeaker, line="line-1", name="Asha")
    await hub.ask(page, NameSpeaker, line="line-2", name="Asha")
    await hub.hear(2, "Haan, theek hai")
    page.catch_up()
    (asha,) = page.shown["speakers"].values()
    assert asha["name"] == "Asha"
    assert [line["speaker"] for line in page.shown["lines"].values()] == [asha["id"]] * 2
    assert page.shown["lines"]["line-2"]["text"] == "Haan, theek hai"


async def test_a_voice_nobody_announced_can_still_be_named(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(2, speaker="speaker-1")
    await hub.ask(page, NameSpeaker, speaker="speaker-1", name="Asha")
    assert page.shown["speakers"]["speaker-1"]["name"] == "Asha"


async def test_a_line_that_is_settled_stays_settled(hub: "Hub", page: "OpenPage") -> None:
    await hub.hear(1, "Ha", settled=False)
    page.catch_up()
    assert page.shown["lines"]["line-1"]["text"] == "Haan"


# The hand, answers and records


def hand(**values: Any) -> HandUp:
    about = {"reason": "left_open", "record": None, "card": "card-a", "lines": ("line-1",), **values}
    return HandUp(at=None, hand=Hand(id="hand-1", sentence="S", **about))


@pytest.mark.parametrize(("request_kind", "because"), [(CallOnHand, "called_on"), (DismissHand, "dismissed")])
async def test_a_raised_hand(hub: "Hub", page: "OpenPage", request_kind: Any, because: str) -> None:
    await hub.publish(hand())
    page.catch_up()
    assert page.shown["hand"]["id"] == "hand-1"
    await hub.said()
    await hub.ask(page, request_kind, hand="hand-1")
    assert page.shown["hand"] is None
    request, down = await hub.said()
    assert (type(request), type(down), down.because) == (request_kind, HandDown, because)
    await hub.ask(page, request_kind, hand="hand-1")
    assert page.refusals[0].because == "not_found"


async def test_a_hand_goes_down_with_the_meeting(hub: "Hub", page: "OpenPage") -> None:
    await hub.publish(hand())
    await hub.ask(page, EndMeeting)
    assert page.shown["hand"] is None
    assert "hand_down" in page.types()


async def test_a_hand_or_answer_about_nothing_is_refused(hub: "Hub", page: "OpenPage") -> None:
    values: dict[str, Any] = {"question": "Why?", "hand": None, "text": "T", "clip": None, "voice": "off", "said": ""}
    made_up = AnswerGiven(at=None, answer=Answer(id="answer-1", records=("decision-x",), **values))
    await hub.publish(hand(card="card-x"), hand(record="decision-x"), hand(lines=("line-x",)), made_up)
    page.catch_up()
    assert page.types() == ["hello", "snapshot"]


async def test_records(hub: "Hub", page: "OpenPage", caplog: pytest.LogCaptureFixture) -> None:
    await hub.publish(RecordWritten(record=record("new", replaces=["decision-old"])))
    assert "there's no decision-old" in caplog.text
    assert hub.engine.records() == {}

    replaced = record(status="replaced", replaced_by="decision-new")
    written = [record(), record("new", replaces=["decision-old"]), replaced]
    await hub.said()
    await hub.publish(*(RecordWritten(record=one) for one in written))
    assert [message.record for message in await hub.said(RecordSaved)] == written
    assert list(hub.engine.records().values()) == [replaced, written[1]]
    await hub.propose(add("new", kind="decision", record="decision-new"))
    page.catch_up()
    assert page.shown["cards"]["card-new"]["status"] == "final"


async def test_the_agent_cannot_rewrite_a_final_decision(hub: "Hub", page: "OpenPage") -> None:
    await hub.publish(RecordWritten(record=record()))
    await hub.propose(add("old", kind="decision", record="decision-old"))
    await hub.propose(change("card-old", text="Something else"))
    page.catch_up()
    assert (page.shown["cards"]["card-old"]["text"], page.shown["suggestions"]) == ("OLD", {})


# Health


async def test_health_is_put_together_from_the_parts(hub: "Hub", page: "OpenPage") -> None:
    ok = ServiceHealth(name="hearing", label="Hearing", state="ok", note="")
    await hub.publish(ok, ServiceHealth(name="voice", label="Voice", state="ok", note=""))
    await hub.publish(ok.model_copy(update={"state": "down", "note": "It doesn't answer."}))
    sound = SoundHealth(state="reconnecting", level=0, behind=1200, microphone=None)
    await hub.publish(sound, sound.model_copy(update={"behind": 1300}))
    page.catch_up()
    health = [event for event in page.got if event["type"] == "health"]
    assert len(health) == 4, "at once when something changes, and otherwise every second"
    assert [service["state"] for service in health[-1]["services"]] == ["down", "ok"]
    assert health[-1]["sound"]["state"] == "reconnecting"
    assert health[-1]["server"]["free_memory_mb"] > 0


# Stopping, going on and falling behind


async def test_everything_is_there_after_a_stop(hub: "Hub", page: "OpenPage", start_hub: "StartHub") -> None:
    await hub.publish(RecordWritten(record=record()), hand(), SoundLost(at=None, gap=Gap(start=100, end=200)))
    await hub.hear(2, speaker="speaker-1")
    await hub.ask(page, NameSpeaker, speaker="speaker-1", name="Asha")
    await hub.ask(page, StepRequest, actions=(change(text="A2"), add("b")))
    await hub.propose(LinkCards(link="link-ab", kind="supports", source="card-a", target="card-b"), change(owner="K"))
    question = FinalQuestion(id="question-1", card="card-b", text="B?", lines=("line-1",))
    await hub.publish(FinalQuestionAsked(at=None, question=question))
    await hub.ask(page, Mute, on=True)
    before = page.shown
    assert before["hand"] and before["questions"] and before["suggestions"] and before["gaps"]

    await hub.stop()
    again = start_hub()
    page = again.open_page()
    assert page.shown == before
    await again.rest()
    assert [type(message) for message in await again.said()] == [MeetingStarted, Mute]
    assert list(again.engine.records()) == ["decision-old"]
    await again.ask(page, StepRequest, actions=(add("c"),))
    assert page.got[-1]["step"]["number"] == before["last_step"] + 1
    assert page.got[-1]["at"] == 2950
    await again.propose(change(owner="Meera"))
    page.catch_up()
    assert list(page.shown["suggestions"]) == ["suggestion-1", "suggestion-2"]
    await again.publish(Speakers(at=None, speakers=(Speaker(id="speaker-1", name="Meera"),)))
    page.catch_up()
    assert page.shown["speakers"]["speaker-1"]["name"] == "Asha"


async def test_a_stop_while_the_meeting_is_ending(hub: "Hub", page: "OpenPage", start_hub: "StartHub") -> None:
    await hub.hear(2, "Bas", settled=False)
    await hub.ask(page, EndMeeting)
    await hub.stop()
    again = start_hub()
    await again.rest()
    page = again.open_page()
    assert page.shown["meeting"]["length"] == 2900
    assert page.shown["lines"]["line-2"] == {**page.shown["lines"]["line-2"], "text": "Bas", "settled": True}
    assert [type(message) for message in await again.said(MeetingStarted, MeetingEnded)] == [
        MeetingStarted,
        MeetingEnded,
    ]


async def test_what_cannot_be_saved_has_not_happened(
    hub: "Hub", page: "OpenPage", monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: Any) -> None:
        raise OSError("the disk is full")

    request = StepRequest(request="same", actions=(add("b"),))
    with monkeypatch.context() as broken:
        broken.setattr(hub.store, "save", full)
        await hub.send(page, request)
        await hub.propose(add("c"))
    assert [refused.because for refused in page.refusals] == ["not_now"]
    assert page.shown["last_step"] == 1
    await hub.send(page, request)
    assert page.shown["last_step"] == 2


async def test_a_page_that_falls_behind_starts_over(
    hub: "Hub", page: "OpenPage", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "MOST_WAITING", 5)
    slow = hub.open_page()
    hub.engine.read(slow.page, '{"type": "undo", "request": "r-1", "step": 99}')
    question = FinalQuestion(id="question-1", card="card-a", text="A?", lines=("line-1",))
    for number in range(2, 20):
        # One change with several messages. A snapshot that takes their place already holds them all.
        await hub.publish(FinalQuestionAsked(at=None, question=question))
        await hub.propose(Withdraw(target="card-a", why="No"), add(str(number)))
        await hub.propose(Undo(step=hub.engine.snapshot().board.last_step - 1))
    assert len(slow.page._waiting) <= 5
    page.catch_up()
    slow.catch_up()
    assert "snapshot" in slow.types()[2:]
    assert [refused.request for refused in slow.refusals] == ["r-1"]
    assert slow.shown == page.shown


async def test_two_copies_cannot_write_to_one_folder(hub: "Hub", start_hub: "StartHub") -> None:
    with pytest.raises(StoreInUse):
        start_hub()


async def test_a_step_ordered_aloud_is_the_persons(hub: "Hub", page: "OpenPage") -> None:
    await hub.propose(change(kind="decision"), author=Author(kind="person", name="Asha"), lines=("line-1",))
    page.catch_up()
    card = page.shown["cards"]["card-a"]
    assert (card["kind"], card["locked"]) == ("decision", True)
