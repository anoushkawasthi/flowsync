"""Does what people ask the agent, one thing after another.

It reads the meeting from what the hub has saved, at the moment it needs it, so it never works with an old board.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from uuid import uuid4

from ..answer import Answered, Asked, LookedUp, open_jobs, write_answer
from ..bus import Bus
from ..claude import Claude
from ..contracts.base import Pattern
from ..contracts.decision import DecisionRecord
from ..contracts.events import (
    AgentChanged,
    AgentState,
    Answer,
    AnswerGiven,
    Ask,
    CallOnHand,
    DismissHand,
    EndMeeting,
    HandDown,
    HandUp,
    Heard,
    Line,
    SoundHealth,
    StopSpeaking,
)
from ..contracts.inside import AnswerPiece, MeetingStarted, SoundReached
from ..hand.called_on import about_the_hand
from ..hub.state import State
from ..hub.store import Store
from ..notes.words import speaker_of
from .calls import Call, CalledSettings, Calls
from .conversation import ConversationBegan, ConversationOver
from .greeting import greet
from .name import Kind, agents_name, ends_the_meeting, only_ruko, shape
from .orders import NOT_CLEAR, Order, carry_out, read_order

log = logging.getLogger(__name__)

NO_VOICE_SECONDS = 0.5
"""When the voice hasn't taken a goodbye by then, it's only written."""
GOODBYE_SECONDS = 10.0
"""A goodbye is over by then, whatever the voice says."""
_AT_ONCE: tuple[Kind, ...] = ("hello", "bye", "end")
"""What's answered without Claude."""

TAKEN: tuple[type[Pattern], ...] = (
    MeetingStarted,
    SoundReached,
    SoundHealth,
    Heard,
    Ask,
    StopSpeaking,
    AgentChanged,
    AnswerGiven,
    HandUp,
    HandDown,
)
"""What it has to be handed, in the order it was published."""


class Agent:
    def __init__(self, bus: Bus, claude: Claude, store: Store, settings: CalledSettings) -> None:
        self._bus = bus
        self._claude = claude
        self._store = store
        self._settings = settings
        self._name = agents_name(settings.misheard)
        self._waiting: asyncio.Queue[Call] = asyncio.Queue()
        self._now: asyncio.Task[None] | None = None
        """What it's doing for one call."""
        self._reading: set[asyncio.Task[Order]] = set()
        """Finding out what an order means. It goes on to its end even if it isn't needed: broken off, a call counts as
        the most it could have cost."""
        self._said_something = False
        self._silenced = False
        """Somebody stopped what it's doing now."""
        self._doing: AgentState = "not_listening"
        self._stops: set[str] = set()
        """Its own requests to be silent that haven't come back to it."""
        self._all_heard = asyncio.Event()
        """Not set while kept sound is still arriving after a lost connection."""
        self._all_heard.set()
        self._clock = 0
        self._hand: str | None = None
        """Its raised hand."""
        self._stop_soon: asyncio.TimerHandle | None = None
        self._ask_soon: asyncio.TimerHandle | None = None
        self._called_soon: asyncio.TimerHandle | None = None
        self._talking = False
        """Whether a conversation with it is on."""
        self._asked_back = False
        """Whether its last answer ended with a question of its own."""
        self._begin(store.latest())

    def take(self, message: Pattern) -> None:
        match message:
            case MeetingStarted() if message.meeting.id != self._meeting:
                self._drop_everything()
                self._begin(self._store.load(message.meeting.id) or State(meeting=message.meeting))
            case SoundReached():
                self._clock = max(self._clock, message.at)
                self._do(self._calls.reach(message.at))
                self._see_whether_its_over()
            case SoundHealth():
                if message.state in ("reconnecting", "catching_up"):
                    self._all_heard.clear()
                else:
                    self._all_heard.set()
            case Heard():
                self._clock = max(self._clock, message.at or 0, message.line.end)
                self._hear(message.line)
            case Ask(text=None):
                self._stop_the_voice()
                self._calls.press(self._clock)
                self._is_called()
            case Ask(text=str(text)):
                self._do(Call("end" if ends_the_meeting(text) else shape(text) or "question", text, "typed"))
            case StopSpeaking():
                if message.request in self._stops:  # it was told by what was said, which may be a new question
                    self._stops.remove(message.request)
                else:
                    self._calls.leave_the_line()
                    self._be_silent()
            case AgentChanged():
                if self._doing == "speaking" != message.state and self._talking:
                    self._calls.answered(self._speaker, self._clock, self._asked_back)
                self._doing = message.state
            case AnswerGiven() if message.answer.hand:
                self._asked_back = _asks_back(message.answer.text)
            case HandUp():
                self._hand = message.hand.id
            case HandDown() if message.hand == self._hand:
                self._hand = None

    async def run(self) -> None:
        """Do what's asked, until it's cancelled."""
        while True:
            call = await self._waiting.get()
            self._now = asyncio.create_task(self._answer(call))
            try:
                await asyncio.wait([self._now])
                if not self._now.cancelled() and (error := self._now.exception()):
                    log.error("something that was asked went wrong", exc_info=error)
                self._rest()
            finally:
                self._now.cancel()
                self._now = None
                self._waiting.task_done()

    @property
    def busy(self) -> bool:
        return self._now is not None or not self._waiting.empty()

    async def settle(self) -> None:
        """Wait until everything that was asked is done."""
        await self._waiting.join()

    # Listening

    def _begin(self, state: State) -> None:
        self._meeting = state.meeting.id if state.meeting else None
        self._clock = state.clock
        self._speaker: str | None = None
        """Whose question was answered last."""
        self._asked_back = False
        self._asked: Call | None = None
        """What it was asked last."""
        self._was_meant: bool | None = None
        """Whether that was meant for it, once that's known."""
        self._made_sure: Call | None = None
        """The same once more, with its name this time."""
        self._hand = next(iter(state.hands), None)
        self._for_the_hand: Line | None = None
        """What was said to it about its hand."""
        self._called_in: str | None = None
        """The line that began the conversation."""
        self._greeted = 0
        """How many have said hello to it."""
        self._looked_up = LookedUp(self._settings.looked_up_minutes)
        earlier = [meeting.id for meeting in self._store.meetings() if meeting.id != self._meeting]
        before = (self._store.load(one) for one in reversed(earlier[: self._settings.meetings_before]))
        self._jobs_before = open_jobs(state for state in before if state)
        """The unfinished jobs of earlier meetings."""
        self._calls = Calls(self._settings, self._name)
        self._calls.skip(line.id for line in state.lines.values() if line.settled)

    def _hear(self, line: Line) -> None:
        question = self._calls.question_before(line)
        self._stop_if_told(line, unless=question is not None and self._knows(question))
        self._begin_if_called(line)
        self._do(self._calls.reach(line.start))
        self._ask_before_its_settled(line, question)
        call = self._calls.hear(line).call
        begun = self._calls.begun
        if begun and begun.lines[-1].id == line.id and self._answer_the_hand(begun):
            self._for_the_hand = begun.lines[-1]
        self._do(call)

    def _ask_before_its_settled(self, line: Line, question: Call | None) -> None:
        """After a question, its name alone is enough to begin: one word can take seconds to settle."""
        if self._ask_soon:
            self._ask_soon.cancel()
            self._ask_soon = None
        if question and not line.settled:
            loop = asyncio.get_running_loop()
            self._ask_soon = loop.call_later(self._settings.stop_seconds, self._do, question)

    def _begin_if_called(self, line: Line) -> None:
        """Begin the conversation before the line has ended, as soon as it's sure that it's for the agent."""
        if self._called_soon:
            self._called_soon.cancel()
            self._called_soon = None
        said = self._name.said(line.text)
        if self._talking or said is None or said.kind in ("bye", "stop", "end") or self._calls.knows(line):
            return
        if line.settled or len(said.words.split()) > 1:
            self._is_called(line)
        else:
            loop = asyncio.get_running_loop()
            self._called_soon = loop.call_later(self._settings.stop_seconds, self._is_called, line)

    def _is_called(self, line: Line | None = None) -> None:
        if not self._talking:
            self._talking = True
            self._called_in = line.id if line else None
            self._bus.publish(ConversationBegan())

    def _see_whether_its_over(self) -> None:
        busy = self.busy or self._doing in ("thinking", "speaking")
        if not (busy or self._calls.may_go_on(self._clock) or self._calls.grows(self._called_in)):
            self._end_the_conversation()

    def _end_the_conversation(self) -> None:
        if self._called_soon:
            self._called_soon.cancel()
            self._called_soon = None
        self._calls.stop()
        if self._talking:
            self._talking = False
            self._bus.publish(ConversationOver())

    def _stop_if_told(self, line: Line, unless: bool) -> None:
        """Stop the voice before the line has ended, unless its name only goes with the question it's answering."""
        if self._stop_soon:
            self._stop_soon.cancel()
            self._stop_soon = None
        if unless or self._calls.knows(line):
            return
        speaking = self._doing == "speaking"
        stops = self._name.stops(line.text) if speaking else None
        if stops == "now" or (stops and line.settled):
            self._stop_the_voice()
            stops = None
        said = self._name.said(line.text)
        ends = said.kind == "stop" if said else speaking and only_ruko(line.text)
        if ends and line.settled:
            self._be_silent()
        elif stops or ends:
            loop = asyncio.get_running_loop()
            then = self._be_silent if ends else self._stop_the_voice
            self._stop_soon = loop.call_later(self._settings.stop_seconds, then)

    def _be_silent(self) -> None:
        """It was told to stop, so it says nothing more until it's called again."""
        self._stop_the_voice()
        self._drop_what_nobody_heard()
        self._silenced = True
        self._end_the_conversation()

    def _stop_the_voice(self) -> None:
        if self._doing == "speaking":
            self._doing = "listening"
            request = uuid4().hex
            self._stops.add(request)
            self._bus.publish(StopSpeaking(request=request))

    def _do(self, call: Call | None) -> None:
        if call is None or (self._for_the_hand and call.lines[-1:] == (self._for_the_hand,)):
            return
        if self._answer_the_hand(call):
            return
        if self._knows(call) and self._asked and (self._asked.how != "follow_up" or self._was_meant):
            return
        if self._knows(call) and self._was_meant is None:
            self._made_sure = call
            if not self._said_something:
                self._think()
            return
        if call.kind == "stop":
            self._be_silent()
        else:
            self._stop_the_voice()
            self._ask(call)

    def _knows(self, call: Call) -> bool:
        """Whether it was asked this already, without its name or before that had settled."""
        known = self._asked.lines if self._asked else ()
        return bool(known and call.lines and known[0].id == call.lines[0].id)

    def _ask(self, call: Call) -> None:
        if call.kind not in _AT_ONCE:  # what follows a greeting in the next line is asked for the first time
            self._asked, self._was_meant, self._made_sure = call, None, None
        self._waiting.put_nowait(call)

    def _think(self) -> None:
        self._doing = "thinking"
        self._bus.publish(AgentChanged(at=None, state="thinking"))

    def _answer_the_hand(self, call: Call) -> bool:
        """Whether this calls on its raised hand or sends it down. Then that's all it does."""
        wants = about_the_hand(call.words) if self._hand else None
        if self._hand is None or wants is None:
            return False
        request = uuid4().hex
        if wants == "call_on":
            self._bus.publish(CallOnHand(request=request, hand=self._hand))
            self._speaker = call.speaker
            self._is_called()
            self._calls.answered(call.speaker, self._clock)
        else:
            self._bus.publish(DismissHand(request=request, hand=self._hand))
        self._hand = None
        return True

    def _drop_what_nobody_heard(self) -> None:
        """Forget what it was asked. An answer that has begun is still written to its end, for the board."""
        while not self._waiting.empty():
            self._waiting.get_nowait()
            self._waiting.task_done()
        if self._now and not self._said_something:
            self._now.cancel()
            self._asked = None

    def _drop_everything(self) -> None:
        self._said_something = False
        self._drop_what_nobody_heard()
        self._end_the_conversation()

    # Doing

    async def _answer(self, call: Call) -> None:
        self._said_something = self._silenced = False
        if call.how != "typed":
            await self._all_heard.wait()
        started = time.monotonic()
        name = f"answer-{uuid4().hex[:12]}"
        asked = Asked(call.words, call.how, call.lines)
        if call.how != "follow_up" and call.kind not in _AT_ONCE:  # the first may well be meant for the others
            self._think()

        def say(piece: str) -> None:
            self._said_something = True
            self._bus.publish(AnswerPiece(answer=name, text=piece))

        answered = await self._find_answer(call, asked, say)
        if self._asked is call:
            self._was_meant = answered is not None
        if answered is None:
            log.info("%r wasn't meant for the agent", call.words)
            if self._asked is call and self._made_sure:
                self._ask(self._made_sure)
            return
        _, records = self._look()
        clips = [record.private.moment for one in answered.records if (record := records.get(one))]
        clip = clips[0].clip if len(clips) == 1 and clips[0] else None
        answer = Answer(
            id=name,
            question=call.words,
            hand=None,
            text=answered.text,
            records=answered.records,
            clip=clip,
            voice="off",
            said="",
        )
        if call.kind == "end":
            await self._end_the_meeting(answer)
            return
        self._bus.publish(AnswerGiven(at=None, answer=answer))
        log.info("answered in %.1f s", time.monotonic() - started)
        if call.kind == "bye":
            self._calls.answered(None, self._clock)
            self._speaker = None
        elif not self._silenced:
            self._speaker, self._asked_back = call.speaker, _asks_back(answered.text)
            self._calls.answered(call.speaker, self._clock, self._asked_back)

    async def _end_the_meeting(self, goodbye: Answer) -> None:
        """End it when the goodbye was heard, unless somebody stopped it or wants something else meanwhile."""
        with self._bus.subscribe(AnswerGiven) as given, suppress(TimeoutError):
            self._bus.publish(AnswerGiven(at=None, answer=goodbye))
            async with asyncio.timeout(NO_VOICE_SECONDS) as limit:
                async for message in given:
                    if message.answer.id != goodbye.id or message.answer == goodbye:
                        continue
                    if message.answer.voice not in ("waiting", "speaking"):
                        break
                    limit.reschedule(asyncio.get_running_loop().time() + GOODBYE_SECONDS)
        if self._silenced or not self._waiting.empty():
            log.info("the meeting goes on")
            return
        self._end_the_conversation()
        self._bus.publish(EndMeeting(request=uuid4().hex))

    async def _find_answer(self, call: Call, asked: Asked, say: Callable[[str], None]) -> Answered | None:
        """What it says, or None if it wasn't meant. The words say what it's asked, and Claude may know better.

        Where the words don't tell, it's read as both at once, so that nobody waits for one after the other.
        """
        if call.kind in _AT_ONCE:
            text = greet(call, self._name_of(call), self._greeted)
            self._greeted += call.kind == "hello"
            say(text)
            return Answered("answer", text)
        before = self._settings.lines_before
        tries = ("order", "question") if call.kind == "order" else ("question", "order")

        def read() -> asyncio.Task[Order]:
            reading = asyncio.create_task(read_order(self._claude, self._look, asked, before))
            self._reading.add(reading)
            reading.add_done_callback(self._reading.discard)
            return reading

        order = read() if call.kind == "unfinished" else None
        for kind in tries:
            if kind == "question":
                answered = await write_answer(
                    self._claude,
                    *self._look(),
                    asked,
                    before,
                    say,
                    lines_of_meeting=self._settings.lines_of_meeting,
                    jobs_before=self._jobs_before,
                    looked_up=self._looked_up,
                )
                if answered.kind == "answer":
                    return answered
                if answered.kind == "not_for_me":
                    return None
            else:
                done = await carry_out(self._bus, await (order or read()), asked)
                if done.meant_for == "order":
                    say(done.say)
                    return Answered("answer", done.say)
                if done.meant_for == "nobody":
                    return None
        say(NOT_CLEAR)  # it's neither a question nor an order, and still said to the agent
        return Answered("answer", NOT_CLEAR)

    def _name_of(self, call: Call) -> str | None:
        """Who says it, by their first name, if that's known."""
        name = speaker_of(call.lines[-1], self._store.latest()) if call.lines else None
        return name.split()[0] if name else None

    def _look(self) -> tuple[State, Mapping[str, DecisionRecord]]:
        return self._store.latest(), self._store.records()

    def _rest(self) -> None:
        if self._doing == "thinking":
            self._doing = "listening"
            self._bus.publish(AgentChanged(at=None, state="listening"))


def _asks_back(text: str) -> bool:
    """Whether the agent waits for a reply after saying this."""
    return text.rstrip().endswith("?") or text == NOT_CLEAR
