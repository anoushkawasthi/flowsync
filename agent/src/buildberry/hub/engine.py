"""The only part that changes a meeting. Pages ask it, other parts publish to it, and every page hears what came out.

Each change is worked out on a copy of the meeting, then saved, and only then shown. If it's refused or can't be
saved, the copy is dropped and nothing has happened.
"""

import asyncio
import logging
import os
import re
import unicodedata
import uuid
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Self

import psutil
from pydantic import TypeAdapter, ValidationError

from ..bus import Bus
from ..contracts.base import Pattern
from ..contracts.decision import DecisionMoment, DecisionRecord
from ..contracts.events import (
    AgentChanged,
    AnswerConflict,
    AnswerFinal,
    AnswerGiven,
    AnswerSuggestion,
    Ask,
    CallOnHand,
    ConflictChoice,
    ConflictQuestion,
    ConflictQuestionAnswered,
    ConflictQuestionAsked,
    DismissHand,
    EndMeeting,
    Feature,
    FinalQuestionAnswered,
    FinalQuestionAsked,
    FromPage,
    FromPageEvent,
    HandDown,
    HandUp,
    Health,
    Heard,
    Hello,
    Line,
    Meeting,
    Money,
    Mute,
    NameSpeaker,
    PauseListening,
    Refused,
    ScreenShown,
    ServerHealth,
    ServiceHealth,
    Snapshot,
    SoundHealth,
    SoundLost,
    Speaker,
    Speakers,
    StartMeeting,
    StepMade,
    StepRequest,
    StopSpeaking,
    Suggestion,
    SuggestionMade,
    ToPageEvent,
    UndoRequest,
)
from ..contracts.inside import (
    ClipCut,
    ForgetTalk,
    MeetingEnded,
    MeetingStarted,
    RecordSaved,
    RecordWritten,
    SoundReached,
    StepsProposed,
)
from ..contracts.replay import StepRefused
from ..contracts.steps import (
    AddCard,
    Author,
    Card,
    CardChanges,
    CardStatus,
    ChangeCard,
    LinkCards,
    LinkKind,
    RefusedBecause,
    Step,
    StepAction,
    Undo,
    Withdraw,
)
from ..settings import Settings
from .state import AnsweredConflict, State, Switches
from .store import Store
from .ticks import JobTicked, JobTickTaken

log = logging.getLogger(__name__)

MOST_WAITING = 500
"""A page this many messages behind gets one snapshot in their place."""

HEALTH_SECONDS = 1.0

type NoClip = Literal["being_cut", "no_sound", "failed", "deleted"]
"""Why a decision can't be heard, as in `DecisionMoment`."""

NAMED_BY_LINE = "speaker-named-"
"""How the ID of a voice starts that a person made by naming one line."""

TAKEN: tuple[type[Pattern], ...] = (
    FromPageEvent,
    Heard,
    Speakers,
    SoundLost,
    AgentChanged,
    AnswerGiven,
    FinalQuestionAsked,
    FinalQuestionAnswered,
    ConflictQuestionAsked,
    HandUp,
    HandDown,
    SoundReached,
    StepsProposed,
    RecordWritten,
    ClipCut,
    ForgetTalk,
    JobTicked,
    SoundHealth,
    ServiceHealth,
    Money,
    ScreenShown,
)
"""What the engine takes from other parts."""

NEEDS: dict[type[FromPageEvent], Feature] = {
    Ask: "ask",
    Mute: "voice",
    StopSpeaking: "voice",
    CallOnHand: "hand",
    DismissHand: "hand",
}
"""What has to be switched on before a page may ask for it."""

ONLY_WITH: dict[Feature, str] = {"meet": "room"}
"""What's switched on only while this service works, by the service's name."""

IN_PLAIN_WORDS: dict[RefusedBecause, str] = {
    "not_found": "That isn't on the board.",
    "already_there": "That's already on the board.",
    "not_allowed": "Only a person can do that.",
    "locked": "Somebody has edited that card.",
    "changed_since": "That has changed since then. Undo the newer change first.",
    "not_valid": "That can't be done here.",
    "not_now": "That can't be done now.",
}

_FROM_PAGE: TypeAdapter[Any] = TypeAdapter(FromPage)


class HubSettings(Settings):
    port: int
    pages: str
    last_words_seconds: float
    busy_load: float
    busy_memory_mb: int


class NotDone(StepRefused):
    """A refusal whose message can be shown to a person as it is."""


class Page:
    """One open page, and what it still has to be sent."""

    def __init__(self, engine: "Engine") -> None:
        self.id = f"page-{uuid.uuid4().hex[:12]}"
        self._engine = engine
        self._kept: deque[str] = deque()
        """What no snapshot holds, so it's never dropped: the greeting and refusals. It goes first."""
        self._waiting: deque[str] = deque()
        self._something = asyncio.Event()

    def send(self, *messages: str) -> None:
        """Send what came of one change. A snapshot in its place holds all of it."""
        self._waiting.extend(messages)
        if len(self._waiting) > MOST_WAITING:
            log.warning("%s is too far behind, so it starts over", self.id)
            self._waiting = deque([self._engine.snapshot().model_dump_json()])
        self._something.set()

    def tell(self, event: Hello | Refused) -> None:
        """Send something that's for this page alone."""
        self._kept.append(event.model_dump_json())
        self._something.set()

    async def next(self) -> str:
        """The next message for this page."""
        while not self._kept and not self._waiting:
            self._something.clear()
            await self._something.wait()
        return (self._kept or self._waiting).popleft()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._engine.leave(self)


@dataclass
class _Change:
    """A change that's being worked out."""

    state: State
    records: dict[str, DecisionRecord]
    shown: list[ToPageEvent] = field(default_factory=list)
    said: list[Pattern] = field(default_factory=list)
    start_over: bool = False
    """Every page gets a new snapshot."""

    def show(self, event: ToPageEvent) -> None:
        """Send it to every page."""
        self.shown.append(event)

    def say(self, message: Pattern) -> None:
        """Publish it to the other parts."""
        self.said.append(message)

    def tell(self, event: ToPageEvent) -> None:
        self.show(event)
        self.say(event)


class Engine:
    def __init__(self, bus: Bus, store: Store, settings: HubSettings, features: tuple[Feature, ...] = ()) -> None:
        store.claim()
        self._bus = bus
        self._store = store
        self._settings = settings
        self._features = features
        self._messages = bus.subscribe(*TAKEN)
        self._state = store.latest()
        self._records = store.records()
        self._pages: set[Page] = set()
        self._sound = SoundHealth(state="off", level=0, behind=0, microphone=None)
        self._services: dict[str, ServiceHealth] = {}
        self._money: dict[str, Money] = {}

    # For pages

    def join(self) -> Page:
        """A new page. It gets everything there is now, and from then on every change."""
        page = Page(self)
        self._greet(page)
        page.send(self.snapshot().model_dump_json())
        self._pages.add(page)
        return page

    def _greet(self, page: Page) -> None:
        page.tell(Hello(at=self._state.now, page=page.id, features=self.features()))

    def features(self) -> tuple[Feature, ...]:
        """What's switched on now."""
        working = {name for name, service in self._services.items() if service.state in ("ok", "slow")}
        return tuple(one for one in self._features if one not in ONLY_WITH or ONLY_WITH[one] in working)

    def leave(self, page: Page) -> None:
        self._pages.discard(page)

    def read(self, page: Page, text: str) -> None:
        """Carry out what a page sent."""
        try:
            request = _FROM_PAGE.validate_json(text)
        except ValidationError as error:
            self._refuse_unreadable(page, text, error)
            return
        self.ask(request, page)

    def snapshot(self) -> Snapshot:
        """Everything there is to show now."""
        return self._state.snapshot(self.health())

    def meeting(self, name: str) -> Snapshot | None:
        """Everything in one meeting, now or earlier. None if there's no such meeting."""
        if self._state.meeting is not None and self._state.meeting.id == name:
            return self.snapshot()
        earlier = self._store.load(name)
        return None if earlier is None else earlier.snapshot(self.health())

    def meetings(self) -> list[Meeting]:
        """Every meeting, the newest first."""
        return self._store.meetings()

    def records(self) -> dict[str, DecisionRecord]:
        """Every decision record by its ID, the oldest first."""
        return dict(self._records)

    def voices_deleted(self, meeting: str) -> None:
        """Note in this meeting's records that their clips are gone."""
        with self._change() as change:
            for record in list(change.records.values()):
                moment = record.private.moment
                if record.shared.meeting_id == meeting and moment and moment.no_clip not in ("no_sound", "deleted"):
                    self._note_clip(change, ClipCut(decision=record.shared.id, clip=None, no_clip="deleted"))

    def health(self) -> Health:
        return Health(
            at=self._state.now,
            sound=self._sound,
            services=tuple(self._services.values()),
            money=tuple(self._money.values()),
            server=server_health(self._settings),
        )

    def ask(self, request: FromPageEvent, page: Page | None = None) -> None:
        """Carry out a request once, however often it comes. Without a page, another part of the program asks."""
        dealt_with, refused = self._store.request(request.request)
        if dealt_with:
            if refused and page:
                page.tell(refused)
            return
        try:
            with self._change() as change:
                if page:
                    self._refuse_if_off(request)
                    change.say(request)
                self._carry_out(change, request)
                self._store.remember(request.request)
        except StepRefused as refusal:
            log.warning("refused %s %s: %s", type(request).__name__, request.request, refusal)
            message = str(refusal) if isinstance(refusal, NotDone) else IN_PLAIN_WORDS[refusal.because]
            refused = Refused(at=self._state.now, request=request.request, because=refusal.because, message=message)
            with self._store.in_one_piece():
                self._store.remember(request.request, refused)
        except Exception:
            # Not remembered, so the page can try the same again.
            log.exception("%s %s went wrong", type(request).__name__, request.request)
            message = "Something went wrong, so nothing was changed. Try again."
            refused = Refused(at=self._state.now, request=request.request, because="not_now", message=message)
        if refused and page:
            page.tell(refused)

    # Running

    async def run(self) -> None:
        """Take what other parts publish, until it's cancelled. The other parts have to be listening already."""
        self._go_on_after_a_stop()
        health = asyncio.create_task(self._tell_health_again_and_again())
        try:
            async for message in self._messages:
                self._take(message)
                await asyncio.sleep(0)  # a part that publishes a lot at once doesn't hold up the pages
        finally:
            health.cancel()

    def _go_on_after_a_stop(self) -> None:
        """Settle what nobody will finish, and tell the other parts if a meeting is still on."""
        state = self._state
        with self._change() as change:
            self._settle_lines(change)
            if state.meeting is None or not state.on:
                return
            change.say(MeetingStarted(meeting=state.meeting))
            if state.switches.ending:
                self._finish(change)
                return
            if state.switches.paused:
                change.say(PauseListening(request=_new_request(), on=True))
            if state.switches.muted:
                change.say(Mute(request=_new_request(), on=True))

    async def _tell_health_again_and_again(self) -> None:
        while True:
            await asyncio.sleep(HEALTH_SECONDS)
            self._tell_health()

    def _tell_health(self) -> None:
        if self._pages:
            self._send(self.health())

    def _take(self, message: Pattern) -> None:
        """Carry out what another part published. Nothing it can say stops the engine."""
        try:
            match message:
                case FromPageEvent():
                    self.ask(message)
                case SoundHealth():
                    worse_or_better = message.state != self._sound.state
                    self._sound = message
                    if worse_or_better:
                        self._tell_health()
                case ServiceHealth():
                    before, features = self._services.get(message.name), self.features()
                    self._services[message.name] = message
                    if features != self.features():
                        for page in self._pages:
                            self._greet(page)
                    if before is None or before.state != message.state:
                        self._tell_health()
                case Money():
                    self._money[message.use] = message
                case RecordWritten():
                    with self._change() as change:
                        self._write_record(change, message.record)
                case ClipCut():
                    with self._change() as change:
                        self._note_clip(change, message)
                case ForgetTalk():
                    self._forget_talk(message.before)
                case JobTicked():
                    with self._change() as change:
                        self._tick(change, message)
                case ScreenShown():  # `screens/` keeps them, so the meeting doesn't change
                    self._send(message)
                case _:
                    with self._change() as change:
                        self._follow(change, message)
        except StepRefused as refusal:
            log.warning("refused %s: %s", type(message).__name__, refusal)
        except Exception:
            log.exception("%s went wrong", type(message).__name__)

    @contextmanager
    def _change(self) -> Iterator[_Change]:
        change = _Change(self._state.copy(), self._records)
        with self._store.in_one_piece():
            yield change
            self._store.save(self._state, change.state)
        self._state, self._records = change.state, change.records
        if change.start_over:
            change.show(self.snapshot())
        self._send(*change.shown)
        for message in change.said:
            self._bus.publish(message)

    def _send(self, *events: ToPageEvent) -> None:
        if self._pages and events:
            texts = [event.model_dump_json() for event in events]
            for page in self._pages:
                page.send(*texts)

    # What other parts publish

    def _follow(self, change: _Change, message: Pattern) -> None:
        state = change.state
        if state.meeting is None:
            raise StepRefused("not_now", "there's no meeting yet")
        if isinstance(message, SoundReached):
            if state.on:
                state.reach(message.at)
            return
        if isinstance(message, ToPageEvent):
            if message.at is None:
                message = message.model_copy(update={"at": state.now})
            else:
                state.reach(message.at)

        match message:
            case Heard():
                self._hear(change, message)
            case Speakers():
                self._add_speakers(change, message)
            case SoundLost():
                state.gaps[str(message.gap.start)] = message.gap
                state.reach(message.gap.end)
                change.show(message)
            case AgentChanged():
                # When it isn't busy, the switches say what it does.
                doing = message.state if state.on and message.state in ("thinking", "speaking") else state.at_rest
                if doing != state.agent:
                    state.agent = doing
                    change.show(message.model_copy(update={"state": doing}))
            case AnswerGiven():
                _refuse_unknown(message.answer.records, change.records)
                state.answers[message.answer.id] = message.answer
                change.show(message)
            case FinalQuestionAsked():
                question = message.question
                card = {card.id: card for card in state.replay.board.cards}.get(question.card)
                if card is None:
                    raise StepRefused("not_found", f"there's no card {question.card}")
                if card.withdrawn is not None or card.kind not in ("idea", "option"):
                    raise StepRefused("not_valid", f"{card.id} isn't an idea or an option that still counts")
                _refuse_unheard(question.lines, state)
                state.questions[question.id] = question
                change.show(message)
            case FinalQuestionAnswered():
                if state.questions.pop(message.question, None):
                    change.show(message)
            case ConflictQuestionAsked():
                self._ask_about_conflict(change, message.question)
            case HandUp():
                hand = message.hand
                if not state.on:
                    raise StepRefused("not_now", "no meeting is on")
                _refuse_unknown([hand.record] if hand.record else [], change.records)
                _refuse_unknown([hand.card] if hand.card else [], {card.id for card in state.replay.board.cards})
                _refuse_unheard(hand.lines, state)
                if any(
                    hand.record == older.record for one in state.conflict_questions.values() for older in one.against
                ):
                    raise StepRefused("not_now", f"the board already asks about {hand.record}")
                state.hands = {hand.id: hand}
                change.show(message)
            case HandDown():
                if state.hands.pop(message.hand, None):
                    change.show(message)
            case StepsProposed():
                self._make(change, message.author, message.actions, message.lines)

    def _hear(self, change: _Change, message: Heard) -> None:
        state, line = change.state, message.line
        before = state.lines.get(line.id)
        if before is not None:
            if before.settled and not line.settled:
                return
            if before.speaker is not None and (line.speaker is None or before.speaker.startswith(NAMED_BY_LINE)):
                line = line.model_copy(update={"speaker": before.speaker})
            if line == before:
                return
        if line.speaker is not None and line.speaker not in state.speakers:
            state.speakers[line.speaker] = Speaker(id=line.speaker, name=None)
            change.tell(Speakers(at=message.at, speakers=tuple(state.speakers.values())))
        state.lines[line.id] = line
        state.reach(line.end)
        event = message.model_copy(update={"line": line})
        change.show(event)
        if line != message.line:
            change.say(event)
        if state.switches.ending and all(line.settled for line in state.lines.values()):
            self._finish(change)

    def _add_speakers(self, change: _Change, message: Speakers) -> None:
        state = change.state
        speakers = dict(state.speakers)
        for speaker in message.speakers:
            before = speakers.get(speaker.id)
            if speaker.name is None and before is not None:
                speaker = before
            speakers[speaker.id] = state.named.get(speaker.id, speaker)
        if speakers == state.speakers:
            return
        state.speakers = speakers
        event = message.model_copy(update={"speakers": tuple(speakers.values())})
        change.show(event)
        if event != message:
            change.say(event)

    def _write_record(self, change: _Change, record: DecisionRecord) -> None:
        """Save what another part wrote. It may not know yet what became of the clip, so the hub keeps that."""
        before = change.records.get(record.shared.id)
        was, now = before and before.private.moment, record.private.moment
        if was and now and (was.start, was.end) == (now.start, now.end):
            record = _with_clip(record, was.clip, was.clip_start, was.no_clip)
        self._save_record(change, record)

    def _note_clip(self, change: _Change, cut: ClipCut) -> None:
        _refuse_unknown([cut.decision], change.records)
        record = change.records[cut.decision]
        if record.private.moment is None:
            raise StepRefused("not_valid", f"{cut.decision} was never said aloud")
        self._save_record(change, _with_clip(record, cut.clip, cut.clip_start, cut.no_clip))

    def _forget_talk(self, before: datetime) -> None:
        with self._change() as change:
            for meeting in self._store.meetings():
                if meeting.length is None or meeting.began_at + timedelta(milliseconds=meeting.length) >= before:
                    continue
                if change.state.meeting and change.state.meeting.id == meeting.id:
                    change.state = change.state.without_talk()  # it's saved at the end of the change
                    change.start_over = True
                elif earlier := self._store.load(meeting.id):
                    self._store.save(earlier, earlier.without_talk())
        self._store.clear_out()

    def _tick(self, change: _Change, tick: JobTicked) -> None:
        shown = change.state.meeting is not None and change.state.meeting.id == tick.meeting
        before = change.state if shown else self._store.load(tick.meeting)
        cards = before.replay.board.cards if before else ()
        job = next((card for card in cards if card.id == tick.card and card.kind == "job"), None)
        change.say(JobTickTaken(tick=tick, taken=job is not None))
        status: CardStatus = "done" if tick.done else "open"
        if before is None or job is None or job.status == status:
            return
        step = ChangeCard(card=job.id, changes=CardChanges(status=status))
        if shown:
            self._make(change, _person(None), (step,))
        else:  # nobody is shown this board live, and other parts would take the step for one in the meeting that's on
            earlier = _Change(before.copy(), change.records)
            self._make(earlier, _person(None), (step,))
            self._store.save(before, earlier.state)

    def _save_record(self, change: _Change, record: DecisionRecord) -> None:
        shared = record.shared
        named = {*shared.replaces, *shared.depends_on, *shared.conflicts_with}
        if shared.replaced_by is not None:
            named.add(shared.replaced_by)
        _refuse_unknown(named, change.records)
        change.records = {**change.records, shared.id: record}
        self._store.save_record(record)
        change.say(RecordSaved(record=record))
        self._close_conflicts(change)

    # What pages ask for

    def _refuse_if_off(self, request: FromPageEvent) -> None:
        needs: Feature | None = NEEDS.get(type(request))
        if isinstance(request, StartMeeting):
            needs = "recordings" if request.mode == "recording" else request.mode
        if needs is not None and needs not in self.features():
            raise NotDone("not_now", "That isn't switched on.")

    def _carry_out(self, change: _Change, request: FromPageEvent) -> None:
        state = change.state
        if isinstance(request, StartMeeting):
            self._start(change, request)
            return
        if state.meeting is None:
            raise NotDone("not_now", "There's no meeting yet.")
        if not state.on and isinstance(
            request, EndMeeting | PauseListening | Mute | Ask | StopSpeaking | CallOnHand | DismissHand
        ):
            raise NotDone("not_now", "No meeting is on.")

        match request:
            case EndMeeting():
                self._end(change)
            case PauseListening():
                self._switch(change, paused=request.on)
            case Mute():
                self._switch(change, muted=request.on)
            case StepRequest():
                self._make(change, _person(request.by), request.actions)
            case UndoRequest():
                self._make(change, _person(request.by), (Undo(step=request.step),))
            case AnswerSuggestion():
                self._answer_suggestion(change, request)
            case AnswerFinal():
                self._answer_final(change, request)
            case AnswerConflict():
                self._answer_conflict(change, request)
            case NameSpeaker():
                self._name_speaker(change, request)
            case CallOnHand() | DismissHand():
                if request.hand not in state.hands:
                    raise NotDone("not_found", "That hand is already down.")
                del state.hands[request.hand]
                because: Literal["called_on", "dismissed"] = (
                    "called_on" if isinstance(request, CallOnHand) else "dismissed"
                )
                change.tell(HandDown(at=state.now, hand=request.hand, because=because))

    def _start(self, change: _Change, request: StartMeeting) -> None:
        if change.state.on:
            raise NotDone("not_now", "A meeting is already on. End it first.")
        began_at = datetime.now().astimezone()
        meeting = Meeting(
            id=self._new_meeting_id(began_at, request.title),
            title=request.title,
            mode=request.mode,
            people=request.people,
            words=request.words,
            began_at=began_at,
            length=None,
        )
        change.state = State(meeting=meeting, agent="listening")
        change.start_over = True
        change.say(MeetingStarted(meeting=meeting))

    def _new_meeting_id(self, began_at: datetime, title: str) -> str:
        letters = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
        words = re.sub(r"[^a-z0-9]+", "-", letters)[:40].strip("-")
        name = f"meeting-{began_at:%Y-%m-%d}" + (f"-{words}" if words else "")
        taken = {meeting.id for meeting in self._store.meetings()}
        number = 1
        while (full := name if number == 1 else f"{name}-{number}") in taken:
            number += 1
        return full

    def _end(self, change: _Change) -> None:
        state = change.state
        if state.switches.ending:
            raise NotDone("not_now", "The meeting is already ending.")
        if all(line.settled for line in state.lines.values()):
            self._finish(change)
            return
        state.switches = state.switches.model_copy(update={"ending": True})
        assert state.meeting is not None
        asyncio.get_running_loop().call_later(self._settings.last_words_seconds, self._end_anyway, state.meeting.id)

    def _end_anyway(self, meeting: str) -> None:
        state = self._state
        if state.meeting is None or state.meeting.id != meeting or not state.switches.ending:
            return
        with self._change() as change:
            self._finish(change)

    def _finish(self, change: _Change) -> None:
        state = change.state
        assert state.meeting is not None
        self._settle_lines(change)
        for hand in state.hands:
            change.tell(HandDown(at=state.now, hand=hand, because="ignored"))
        state.hands = {}
        change.tell(AgentChanged(at=state.now, state="not_listening"))
        state.meeting = state.meeting.model_copy(update={"length": state.clock})
        state.switches = Switches()
        state.agent = state.at_rest
        change.start_over = True
        change.say(MeetingEnded(meeting=state.meeting))

    def _settle_lines(self, change: _Change) -> None:
        """Keep lines that nobody will finish as they were last heard."""
        for line in list(change.state.lines.values()):
            if not line.settled:
                settled: Line = line.model_copy(update={"settled": True})
                change.state.lines[line.id] = settled
                change.tell(Heard(at=change.state.now, line=settled))

    def _switch(self, change: _Change, **switches: bool) -> None:
        state = change.state
        state.switches = state.switches.model_copy(update=switches)
        if state.agent != state.at_rest:
            state.agent = state.at_rest
            change.tell(AgentChanged(at=state.now, state=state.agent))

    def _answer_suggestion(self, change: _Change, request: AnswerSuggestion) -> None:
        state = change.state
        suggestion = state.suggestions.get(request.suggestion)
        if suggestion is None:
            raise NotDone("not_found", "There's no such suggestion.")
        if suggestion.state != "open":
            raise NotDone("changed_since", "Somebody has already answered that.")
        if request.take:
            self._make(change, _person(request.by), (suggestion.action,), suggestion.lines)
        answered = suggestion.model_copy(update={"state": "taken" if request.take else "dismissed"})
        state.suggestions[suggestion.id] = answered
        change.tell(SuggestionMade(at=state.now, suggestion=answered))

    def _answer_final(self, change: _Change, request: AnswerFinal) -> None:
        state = change.state
        question = state.questions.pop(request.question, None)
        if question is None:
            raise NotDone("not_found", "That question is already closed.")
        action: StepAction | None = None
        if request.answer == "final":
            action = ChangeCard(card=question.card, changes=CardChanges(kind="decision", status="final"))
        elif request.answer == "not_a_decision":
            action = Withdraw(target=question.card, why="Not a decision")
        if action is not None:
            # The last line is the one that settled it.
            self._make(change, _person(request.by), (action,), question.lines[-1:])
        change.tell(FinalQuestionAnswered(at=state.now, question=question.id, answer=request.answer))

    def _name_speaker(self, change: _Change, request: NameSpeaker) -> None:
        state = change.state
        if request.speaker is not None:
            if request.speaker not in state.speakers:
                raise NotDone("not_found", "There's no such voice in this meeting.")
            speaker = Speaker(id=request.speaker, name=request.name)
        else:
            assert request.line is not None
            line = state.lines.get(request.line)
            if line is None:
                raise NotDone("not_found", "There's no such line in this meeting.")
            by_line = [one for name, one in state.speakers.items() if name.startswith(NAMED_BY_LINE)]
            same_name = [one for one in by_line if one.name == request.name]
            speaker = same_name[0] if same_name else Speaker(id=f"{NAMED_BY_LINE}{len(by_line) + 1}", name=request.name)
        state.speakers[speaker.id] = state.named[speaker.id] = speaker
        change.tell(Speakers(at=state.now, speakers=tuple(state.speakers.values())))
        if request.line is not None:
            line = state.lines[request.line].model_copy(update={"speaker": speaker.id})
            state.lines[line.id] = line
            change.tell(Heard(at=state.now, line=line))

    # Steps

    def _make(
        self, change: _Change, author: Author, actions: tuple[StepAction, ...], lines: tuple[str, ...] = ()
    ) -> None:
        """Make all of these steps, or raise `StepRefused` at the first one that isn't allowed."""
        _refuse_unheard(lines, change.state)
        undone: set[int] = set()
        """The steps of answers that were undone as a whole."""
        for action in actions:
            if isinstance(action, Undo) and author.kind == "person":
                if action.step in undone:
                    continue
                if answered := _answer_with(change.state, action.step):
                    self._undo_answer(change, author, answered, lines)
                    undone.update(answered.steps)
                    continue
            self._make_one(change, author, action, lines)
        self._close_questions(change)
        self._close_conflicts(change)

    def _make_one(self, change: _Change, author: Author, action: StepAction, lines: tuple[str, ...] = ()) -> None:
        """Make this step, or suggest it if a person has edited what the agent wants to change."""
        state = change.state
        step = Step(number=state.replay.next_number, at=state.clock, author=author, lines=lines, action=action)
        try:
            state.replay.check(action, author, {name: record.shared for name, record in change.records.items()})
        except StepRefused as refusal:
            if refusal.because != "locked":
                raise
            state.replay.copy().apply(step)  # one that a person could never take is refused
            self._suggest(change, action, lines)
        else:
            touched = state.replay.apply(step)
            state.steps.append(step)
            change.tell(StepMade(at=state.now, step=step, cards=touched.cards, links=touched.links))

    def _suggest(self, change: _Change, action: StepAction, lines: tuple[str, ...]) -> None:
        state = change.state
        if any(one.state == "open" and one.action == action for one in state.suggestions.values()):
            return
        name = f"suggestion-{len(state.suggestions) + 1}"
        suggestion = Suggestion(id=name, at=state.clock, action=action, lines=lines, state="open")
        state.suggestions[name] = suggestion
        change.tell(SuggestionMade(at=state.now, suggestion=suggestion))

    def _close_questions(self, change: _Change) -> None:
        """A question goes when its card was settled or withdrawn on the board itself."""
        state = change.state
        cards = {card.id: card for card in state.replay.board.cards}
        for question in list(state.questions.values()):
            card = cards[question.card]
            if card.withdrawn is None and card.kind != "decision":
                continue
            del state.questions[question.id]
            answer: Literal["final"] | None = "final" if card.withdrawn is None else None
            change.tell(FinalQuestionAnswered(at=state.now, question=question.id, answer=answer))

    # A new decision that goes against an older one

    def _ask_about_conflict(self, change: _Change, question: ConflictQuestion) -> None:
        state = change.state
        _refuse_unknown([older.record for older in question.against], change.records)
        _refuse_unknown([question.card], {card.id for card in state.replay.board.cards})
        if any(one.card == question.card for one in state.conflict_questions.values()):
            raise StepRefused("already_there", f"the board already asks about {question.card}")
        standing = _still_to_ask(change, question)
        if standing is None:
            raise StepRefused("not_valid", f"{question.card} and what it goes against aren't all final any more")
        asked = {older.record for older in standing.against}
        for hand in [hand for hand in state.hands.values() if hand.record in asked]:
            del state.hands[hand.id]
            change.tell(HandDown(at=state.now, hand=hand.id, because="settled"))
        state.conflict_questions[question.id] = standing
        change.show(ConflictQuestionAsked(at=state.now, question=standing))

    def _answer_conflict(self, change: _Change, request: AnswerConflict) -> None:
        state = change.state
        question = state.conflict_questions.pop(request.question, None)
        if question is None:
            raise NotDone("not_found", "That question is already closed.")
        # The older decisions have to be on the board to be linked. Undoing the answer leaves them there.
        person = _person(request.by)
        older = [self._on_board(change, person, one.record) for one in question.against if request.answer != "cancel"]
        first = state.replay.next_number
        for action in _answer_steps(state, question.card, older, request.answer):
            self._make_one(change, person, action)
        steps = tuple(range(first, state.replay.next_number))
        answered = AnsweredConflict(question=question, answer=request.answer, steps=steps)
        state.answered_conflicts[question.id] = answered
        change.tell(ConflictQuestionAnswered(at=state.now, question=question.id, answer=request.answer))
        self._close_conflicts(change)  # another question may be about the same decisions

    def _on_board(self, change: _Change, person: Author, record: str) -> str:
        """The card that stands for this record. It's added if the decision is from an earlier meeting."""
        if card := _card_of(change.state, record):
            return card.id
        taken = {card.id for card in change.state.replay.board.cards}
        name = f"card-{record.removeprefix('decision-')}"
        if name in taken:
            name = f"card-{uuid.uuid4().hex[:12]}"
        title = change.records[record].shared.title
        self._make_one(change, person, AddCard(card=name, kind="decision", text=title, record=record))
        return name

    def _undo_answer(self, change: _Change, author: Author, answered: AnsweredConflict, lines: tuple[str, ...]) -> None:
        """Undo every step of an answer and ask again. Undoing that brings the answer back."""
        state, question = change.state, answered.question
        first = state.replay.next_number
        for step in reversed(answered.steps):
            self._make_one(change, author, Undo(step=step), lines)
        steps, undone = tuple(range(first, state.replay.next_number)), not answered.undone
        state.answered_conflicts[question.id] = answered.model_copy(update={"steps": steps, "undone": undone})
        if undone:
            state.conflict_questions[question.id] = question
            change.tell(ConflictQuestionAsked(at=state.now, question=question))
        elif state.conflict_questions.pop(question.id, None):
            change.tell(ConflictQuestionAnswered(at=state.now, question=question.id, answer=answered.answer))

    def _close_conflicts(self, change: _Change) -> None:
        """A question goes when the new decision, or every older one, doesn't count any more."""
        state = change.state
        for question in list(state.conflict_questions.values()):
            standing = _still_to_ask(change, question)
            if standing is None:
                del state.conflict_questions[question.id]
                change.tell(ConflictQuestionAnswered(at=state.now, question=question.id, answer=None))
            elif standing != question:
                state.conflict_questions[question.id] = standing
                change.tell(ConflictQuestionAsked(at=state.now, question=standing))

    def _refuse_unreadable(self, page: Page, text: str, error: ValidationError) -> None:
        problem = error.errors(include_input=False, include_url=False)[0]
        where = ".".join(map(str, problem["loc"]))
        log.warning("%s sent something that isn't a request: %s: %s", page.id, where, problem["msg"])
        try:
            request = TypeAdapter(dict[str, Any]).validate_json(text).get("request")
            refused = Refused(
                at=self._state.now, request=request, because="not_valid", message=IN_PLAIN_WORDS["not_valid"]
            )
        except ValidationError:
            return  # it can't be answered, because it has no name
        page.tell(refused)


def server_health(settings: HubSettings) -> ServerHealth:
    load = os.getloadavg()[0] / (os.cpu_count() or 1)
    free = psutil.virtual_memory().available // 1_000_000
    too_busy = load > settings.busy_load or free < settings.busy_memory_mb
    return ServerHealth(load=round(load, 2), free_memory_mb=free, too_busy=too_busy)


def _with_clip(record: DecisionRecord, clip: str | None, start: int | None, no_clip: NoClip | None) -> DecisionRecord:
    moment = record.private.moment
    assert moment is not None
    changed = DecisionMoment.model_validate(
        moment.model_dump() | {"clip": clip, "clip_start": start, "no_clip": no_clip}
    )
    return record.model_copy(update={"private": record.private.model_copy(update={"moment": changed})})


def _is_final(card: Card) -> bool:
    return card.kind == "decision" and card.status == "final" and card.withdrawn is None


def _card_of(state: State, record: str) -> Card | None:
    """The card on the board that stands for this record."""
    cards = [card for card in state.replay.board.cards if card.record == record and card.withdrawn is None]
    return cards[-1] if cards else None


def _still_to_ask(change: _Change, question: ConflictQuestion) -> ConflictQuestion | None:
    """The question with the older decisions that still count. None if there's nothing left to ask."""
    cards = {card.id: card for card in change.state.replay.board.cards}

    def counts(record: str) -> bool:
        card = _card_of(change.state, record)  # the record follows the board a moment later
        return _is_final(card) if card else change.records[record].shared.status == "final"

    against = tuple(older for older in question.against if counts(older.record))
    if not against or not _is_final(cards[question.card]):
        return None
    return question if against == question.against else question.model_copy(update={"against": against})


def _answer_steps(state: State, card: str, older: list[str], answer: ConflictChoice) -> tuple[StepAction, ...]:
    """What this answer does to the board."""
    if answer == "cancel":
        made_final = state.replay.last_step_on(card, {"kind", "status", "withdrawn"})
        assert made_final is not None
        return (Undo(step=made_final),)
    kind: LinkKind = "replaces" if answer == "replace" else "conflicts_with"
    steps: list[StepAction] = []
    for one in older:
        steps.append(LinkCards(link=f"link-{uuid.uuid4().hex[:12]}", kind=kind, source=card, target=one))
        if answer == "replace":
            steps.append(ChangeCard(card=one, changes=CardChanges(status="replaced")))
    return tuple(steps)


def _answer_with(state: State, step: int) -> AnsweredConflict | None:
    """The answer that this step belongs to."""
    return next((one for one in state.answered_conflicts.values() if step in one.steps), None)


def _person(name: str | None) -> Author:
    return Author(kind="person", name=name)


def _new_request() -> str:
    return uuid.uuid4().hex


def _refuse_unknown(names: Any, there: Any) -> None:
    for name in names:
        if name not in there:
            raise StepRefused("not_found", f"there's no {name}")


def _refuse_unheard(lines: tuple[str, ...], state: State) -> None:
    for name in lines:
        if name not in state.lines or not state.lines[name].settled:
            raise StepRefused("not_found", f"there's no settled line {name}")
