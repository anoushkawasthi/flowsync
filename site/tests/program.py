"""The real program, with the sample meeting in it and a scripted agent that answers the board's buttons.

    uv run --project ../agent python tests/program.py [--until question|hand|speaking|end] [--speed 1] [--from-page]
                                                   [--call in_call]

It plays the sample as far as `--until` at once, and the rest at `--speed`, or not at all at 0. With `--from-page`, the
meeting begins when a page starts one, and whoever is at the page settles the questions. That page's microphone
opens and its level shows, but the words are the sample's. Nothing is sent to any paid service.

With `--call`, a page can bring the agent into a Google Meet call, in a made-up room that has no browser. It says how
the first try ends: `in_call`, or one of the ways it can go wrong. The meeting begins once the agent is in.
"""

import argparse
import asyncio
import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

from room import ENDS, Room

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    AnswerGiven,
    Ask,
    CallOnHand,
    EndMeeting,
    Feature,
    FinalQuestionAsked,
    HandUp,
    Heard,
    SoundHealth,
    StartMeeting,
    StopSpeaking,
)
from buildberry.contracts.inside import MeetingStarted, StepsProposed
from buildberry.discover import Part
from buildberry.hub import sample
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import serve
from buildberry.settings import load
from buildberry.sound.socket import line_of

FEATURES: tuple[Feature, ...] = ("recordings", "final_question", "ask", "hand", "voice")
REST = ("decision-rest-api",)
WORD_SECONDS = 0.26


def reached(until: str, message: Pattern) -> bool:
    match until:
        case "question":
            return isinstance(message, FinalQuestionAsked)
        case "hand":
            return isinstance(message, HandUp)
        case "speaking":
            return isinstance(message, AnswerGiven) and message.answer.voice == "speaking"
    return isinstance(message, EndMeeting)


class Agent:
    """Answers what a page asks, with the sample's own answer."""

    def __init__(self, bus: Bus) -> None:
        self._bus = bus
        self._asked = bus.subscribe(Ask, CallOnHand, StopSpeaking, HandUp, Heard)
        self._sentence = ""
        self._speaking: asyncio.Task[None] | None = None
        self._answer: Answer | None = None

    async def run(self) -> None:
        waiting = False
        async for message in self._asked:
            match message:
                case HandUp():
                    self._sentence = message.hand.sentence
                case CallOnHand():
                    self._start(None, message.hand, self._sentence)
                case Ask(text=None):
                    waiting = True
                case Ask(text=text):
                    self._start(text, None, "API ke liye REST final hua tha.")
                case Heard(line=line) if waiting and line.settled:
                    waiting = False
                    self._start(line.text, None, "API ke liye REST final hua tha.")
                case StopSpeaking() if self._speaking:
                    self._speaking.cancel()

    def _start(self, question: str | None, hand: str | None, text: str) -> None:
        if self._speaking:
            self._speaking.cancel()
        self._speaking = asyncio.create_task(self._speak(question, hand, text))

    async def _speak(self, question: str | None, hand: str | None, text: str) -> None:
        name = f"answer-{uuid.uuid4().hex[:8]}"
        answer = Answer(
            id=name, question=question, hand=hand, text=text, records=REST, clip=None, voice="waiting", said=""
        )
        said: list[str] = []
        try:
            if question:
                self._bus.publish(AgentChanged(at=None, state="thinking"))
                await asyncio.sleep(1.2)
            self._bus.publish(AgentChanged(at=None, state="speaking"))
            for word in text.split():
                self._give(answer, "speaking", said)
                await asyncio.sleep(WORD_SECONDS)
                said.append(word)
            self._give(answer, "finished", said)
        except asyncio.CancelledError:
            self._give(answer, "cut_off", said)
        self._bus.publish(AgentChanged(at=None, state="listening"))

    def _give(self, answer: Answer, voice: str, said: list[str]) -> None:
        self._bus.publish(
            AnswerGiven(at=None, answer=answer.model_copy(update={"voice": voice, "said": " ".join(said)}))
        )


def script(by_page: bool) -> Iterator[tuple[int, Pattern]]:
    for at, message in sample.messages():
        if by_page and isinstance(message, StartMeeting | EndMeeting | SoundHealth):
            continue
        if by_page and isinstance(message, StepsProposed) and message.author.kind == "person":
            continue
        yield at, message


async def main(bus: Bus, until: str | None, speed: float, by_page: bool, call: str | None) -> None:
    started = bus.subscribe(MeetingStarted)
    agent = asyncio.create_task(Agent(bus).run())
    line = asyncio.create_task(line_of(bus).run()) if by_page else None
    room = asyncio.create_task(Room(bus, call).run()) if call else None
    await asyncio.sleep(0.2)
    messages = script(by_page)
    if by_page:
        await anext(aiter(started))
    now = 0
    if until:
        for at, message in messages:
            now = at
            bus.publish(message)
            if reached(until, message):
                break
    if speed == 0:
        await agent
    for at, message in messages:
        await asyncio.sleep((at - now) / 1000 / speed)
        now = at
        bus.publish(message)
    await asyncio.gather(*(task for task in (agent, line, room) if task))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", choices=["question", "hand", "speaking", "end"])
    parser.add_argument("--speed", type=float, default=1)
    parser.add_argument("--from-page", action="store_true")
    parser.add_argument("--call", choices=ENDS)
    given = parser.parse_args()
    by_page = given.from_page or given.call is not None
    print(f"{brand().product.name} with the sample meeting", flush=True)
    # Only a meeting that a page starts has that page's microphone.
    features: tuple[Feature, ...] = ("table", *FEATURES) if by_page else FEATURES
    if given.call:
        features = (*features, "meet")
    with TemporaryDirectory(prefix="buildberry-site-") as data:
        os.environ["BUILDBERRY_DATA"] = data
        part = Part("sample", lambda bus: main(bus, given.until, given.speed, by_page, given.call), features)
        serve(load("hub", HubSettings), [part], Path(data))
