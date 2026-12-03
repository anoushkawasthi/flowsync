"""The samples follow the patterns, and the sample meeting holds together from start to end."""

import json
from datetime import timedelta
from itertools import pairwise
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter

from buildberry.contracts.call import BringIn, CallState
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import (
    AgentChanged,
    AnswerGiven,
    FinalQuestionAnswered,
    FinalQuestionAsked,
    FromPage,
    HandDown,
    HandUp,
    Health,
    Heard,
    Line,
    Meeting,
    Snapshot,
    SoundLost,
    Speakers,
    StepMade,
    SuggestionMade,
    ToPage,
)
from buildberry.contracts.pr_check import PullRequestCheck, PullRequestResult
from buildberry.contracts.replay import Replay, replay
from buildberry.contracts.sound import SoundFromProgram, SoundToProgram
from buildberry.contracts.steps import Board, Step
from buildberry.places import CONTRACTS

SAMPLES = CONTRACTS / "samples"


def read(name: str) -> Any:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def schema_of(file: str) -> Any:
    return json.loads((CONTRACTS / f"{file}.schema.json").read_text(encoding="utf-8"))


def sound(side: str) -> list[Any]:
    return [turn["message"] for turn in read("sound.json") if turn["from"] == side]


EVENTS = TypeAdapter[list[Any]](list[ToPage]).validate_python(read("meeting/events.json"))
TALK = TypeAdapter(list[Line]).validate_python(read("meeting/talk.json"))
STEPS = TypeAdapter(list[Step]).validate_python(read("meeting/steps.json"))
DECISIONS = TypeAdapter(list[DecisionRecord]).validate_python(read("meeting/decisions.json"))
MEETING = Meeting.model_validate(read("meeting/meeting.json"))
BOARD = Board.model_validate(read("meeting/board.json"))


@pytest.mark.parametrize(
    ("things", "kind", "schema", "name"),
    [
        (read("meeting/events.json") + read("other-events.json"), ToPage, "events", "ToPage"),
        (read("meeting/requests.json") + read("other-requests.json"), FromPage, "events", "FromPage"),
        (read("meeting/talk.json"), Line, "events", "Line"),
        ([read("meeting/meeting.json")], Meeting, "events", "Meeting"),
        (read("meeting/steps.json"), Step, "steps", "Step"),
        ([read("meeting/board.json")], Board, "steps", "Board"),
        (read("meeting/decisions.json"), DecisionRecord, "decision", "DecisionRecord"),
        ([pr["input"] for pr in read("pull-requests.json")], PullRequestCheck, "pr_check", "PullRequestCheck"),
        ([pr["output"] for pr in read("pull-requests.json")], PullRequestResult, "pr_check", "PullRequestResult"),
        ([read("call.json")["ask"]], BringIn, "call", "BringIn"),
        (read("call.json")["states"], CallState, "call", "CallState"),
        (sound("receiver"), SoundToProgram, "sound", "SoundToProgram"),
        (sound("program"), SoundFromProgram, "sound", "SoundFromProgram"),
    ],
)  # fmt: skip
def test_samples_follow_the_python_and_the_json_pattern(things: list[Any], kind: Any, schema: str, name: str) -> None:
    by_json = Draft202012Validator({**schema_of(schema), "$ref": f"#/$defs/{name}"})
    by_python = TypeAdapter[Any](kind)
    assert things
    for thing in things:
        by_json.validate(thing)
        assert by_python.dump_python(by_python.validate_python(thing), mode="json") == thing


def test_there_is_a_sample_of_every_message() -> None:
    events = {event["type"] for event in read("meeting/events.json") + read("other-events.json")}
    requests = {event["type"] for event in read("meeting/requests.json") + read("other-requests.json")}
    sounds = {turn["message"]["type"] for turn in read("sound.json")}
    defs = {file: schema_of(file)["$defs"] for file in ("events", "sound")}
    assert events == set(defs["events"]["ToPage"]["discriminator"]["mapping"])
    assert requests == set(defs["events"]["FromPage"]["discriminator"]["mapping"])
    assert sounds == {
        kind
        for direction in ("SoundToProgram", "SoundFromProgram")
        for kind in defs["sound"][direction]["discriminator"]["mapping"]
    }
    assert {step.action.op for step in STEPS} == {"add", "change", "link", "withdraw", "undo"}


def test_playing_the_steps_gives_the_final_board() -> None:
    assert replay(STEPS) == BOARD
    assert BOARD.last_step == len(STEPS)


def test_every_step_was_allowed_when_it_was_made() -> None:
    """A record can be named from the moment it was decided. A replaced one was final until then."""
    board = Replay()
    for step in STEPS:
        so_far = MEETING.began_at + timedelta(milliseconds=step.at)
        final = {"status": "final", "replaced_by": None}
        records = {
            record.shared.id: record.shared.model_copy(update=final)
            for record in DECISIONS
            if record.shared.decided_at <= so_far
        }
        board.check(step.action, step.author, records)
        board.apply(step)


def test_the_events_tell_the_same_story() -> None:
    assert [event.step for event in EVENTS if isinstance(event, StepMade)] == STEPS
    assert [event.line for event in EVENTS if isinstance(event, Heard) and event.line.settled] == TALK

    snapshots = [event for event in EVENTS if isinstance(event, Snapshot)]
    assert snapshots[0].board == Board(last_step=0)
    assert snapshots[-1].board == BOARD
    assert snapshots[-1].lines == tuple(TALK)
    assert snapshots[-1].meeting == MEETING


def test_a_page_that_follows_the_events_ends_up_with_the_last_snapshot() -> None:
    """Also shows how little a page has to do: put things where their ID is."""
    start, end = (event for event in EVENTS if isinstance(event, Snapshot))
    cards, links, lines, answers, suggestions, questions, gaps = {}, {}, {}, {}, {}, {}, []
    hand, speakers, state = start.hand, start.speakers, start.agent
    for event in EVENTS:
        match event:
            case StepMade():
                cards |= {card.id: card for card in event.cards}
                links |= {link.id: link for link in event.links}
            case Heard():
                lines[event.line.id] = event.line
            case AnswerGiven():
                answers[event.answer.id] = event.answer
            case SuggestionMade():
                suggestions[event.suggestion.id] = event.suggestion
            case FinalQuestionAsked():
                questions[event.question.id] = event.question
            case FinalQuestionAnswered():
                del questions[event.question]
            case HandUp():
                assert hand is None
                hand = event.hand
            case HandDown():
                assert hand is not None and hand.id == event.hand
                hand = None
            case Speakers():
                speakers = event.speakers
            case SoundLost():
                gaps.append(event.gap)
            case AgentChanged():
                state = event.state
    assert tuple(cards.values()) == end.board.cards
    assert tuple(links.values()) == end.board.links
    assert tuple(lines.values()) == end.lines
    assert tuple(answers.values()) == end.answers
    assert tuple(kept for kept in suggestions.values() if kept.state == "open") == end.suggestions
    assert tuple(questions.values()) == end.final_questions
    assert (hand, speakers, tuple(gaps), state) == (end.hand, end.speakers, end.gaps, end.agent)


def test_every_time_is_a_moment_of_the_meeting() -> None:
    assert MEETING.length is not None
    times = [event.at for event in EVENTS if event.at is not None]
    assert times == sorted(times)
    assert times[-1] == MEETING.length
    assert [step.at for step in STEPS] == sorted(step.at for step in STEPS)
    for line, after in pairwise(TALK):
        assert line.start < line.end <= after.start
    assert TALK[-1].end <= MEETING.length


def test_everything_named_exists_and_was_heard_before() -> None:
    settled = {event.line.id: event.at for event in EVENTS if isinstance(event, Heard) and event.line.settled}
    records = {record.shared.id for record in DECISIONS}
    for event in EVENTS:
        lines: tuple[str, ...] = ()
        match event:
            case StepMade():
                lines = event.step.lines
            case SuggestionMade():
                lines = event.suggestion.lines
            case FinalQuestionAsked():
                lines = event.question.lines
            case HandUp():
                lines = event.hand.lines
                assert event.hand.record in records
            case AnswerGiven():
                assert set(event.answer.records) <= records
                assert event.answer.text.startswith(event.answer.said)
        assert all(settled[line] <= event.at for line in lines)
    assert {card.record for card in BOARD.cards if card.record} <= records


def test_the_decisions_say_what_was_said() -> None:
    by_id = {record.shared.id: record for record in DECISIONS}
    names = {speaker.id: speaker.name for speaker in EVENTS[-1].speakers}
    said = {line.text: line for line in TALK}
    for record in DECISIONS:
        shared, moment = record.shared, record.private.moment
        assert {*shared.replaces, *shared.depends_on, *shared.conflicts_with} <= set(by_id)
        assert all(by_id[old].shared.replaced_by == shared.id for old in shared.replaces)
        if shared.meeting_id != MEETING.id:
            continue
        assert moment is not None
        line = said[moment.words]
        assert (moment.start, moment.end, moment.speaker) == (line.start, line.end, names[line.speaker])
        assert shared.decided_at == MEETING.began_at + timedelta(milliseconds=moment.end)


def test_no_persons_name_is_in_a_shared_decision() -> None:
    shared = json.dumps([record.shared.model_dump(mode="json") for record in DECISIONS])
    assert not [name for name in MEETING.people if name in shared]


def test_the_conflicts_quote_what_is_there() -> None:
    for sample in read("pull-requests.json"):
        check = PullRequestCheck.model_validate(sample["input"])
        decisions = {decision.id: decision for decision in check.decisions}
        files = {file.path: file for file in check.files}
        for conflict in PullRequestResult.model_validate(sample["output"]).conflicts:
            decision = decisions[conflict.decision]
            assert decision.status == "final"
            assert conflict.decision_words in (decision.choice, decision.why, decision.title)
            changed = [line for line in files[conflict.file].lines if line.kind != "same"]
            assert any(line.number == conflict.line and conflict.code_words in line.text for line in changed)


def test_health_says_what_is_left() -> None:
    health = [event for event in EVENTS if isinstance(event, Health)]
    health.append(TypeAdapter[Any](ToPage).validate_python(read("other-events.json")[-1]))
    for money in (money for event in health for money in event.money):
        assert money.left_usd == pytest.approx(money.limit_usd - money.spent_usd)
