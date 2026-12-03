"""Play the meeting through all the parts together, as it was heard in a real run.

    uv run python -m tests.whole.play                with the saved replies, for free
    uv run python -m tests.whole.play --real         with real calls, which are paid for
    uv run python -m tests.whole.play --real --save  the same, and the replies are saved for the next time

The hub, the notes, the agent, its hand, its voice, the clips and the project's repo are the real ones. The lines in
`heard.json` are what Soniox made of `meeting.ogg`. The meeting waits whenever a part is at work, so the same replies
always give the same meeting. A made-up person answers each "Final?" by the right answers.
"""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from pydantic import TypeAdapter

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.called import agent as called
from buildberry.called.calls import called_settings
from buildberry.called.conversation import ConversationBegan, ConversationOver
from buildberry.claude import Claude, Trace
from buildberry.claude.offline import Replies
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    AnswerFinal,
    AnswerGiven,
    EndMeeting,
    FinalChoice,
    FinalQuestion,
    FinalQuestionAsked,
    Hand,
    HandDown,
    HandUp,
    Heard,
    Line,
    Meeting,
    NameSpeaker,
    Snapshot,
    SoundHealth,
)
from buildberry.contracts.inside import RecordSaved, SoundReached
from buildberry.contracts.sound import (
    MICROPHONE_BYTES,
    PIECE_MS,
    Play,
    Played,
    PlaySent,
    SoundFromProgram,
    SoundHello,
    StopPlaying,
    pack_piece,
)
from buildberry.hand import watch
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.moments import clips as moments
from buildberry.notes import follow
from buildberry.publish import publisher
from buildberry.publish.repo import ProjectSettings
from buildberry.settings import load
from buildberry.sound.clock import Piece
from buildberry.sound.saver import Saver
from buildberry.sound.socket import Connection, SoundLine, line_of
from buildberry.voice import speak
from buildberry.voice.own import own_words

from .meeting import HERE, earlier_records, right_answer, the_meeting

BEGAN_AT = datetime.fromisoformat("2026-12-03T15:00:00+05:30")
"""A Thursday. Days such as "Sunday" depend on it, so it's always the same."""
SETTLES_AFTER = 1000
SILENCE = 12_000
WORD = b"\x00\x20" * (24 * 280)
"""How a word sounds here. It takes 280 milliseconds, as in the real run."""
SOUND = b"\x01\x00" * (MICROPHONE_BYTES // 2)
"""How the room sounds in the clips."""

_FROM_PROGRAM: TypeAdapter[Any] = TypeAdapter(SoundFromProgram)


def heard() -> tuple[dict[str, str], list[Line]]:
    """Whose voice is whose, and every line."""
    found = json.loads((HERE / "heard.json").read_text("utf-8").replace("{agent}", brand().agent.name))
    lines = [
        Line(id=f"line-{number}", speaker=speaker, text=text, start=start, end=end, settled=True)
        for number, (speaker, start, end, text) in enumerate(found["lines"], 1)
    ]
    return found["voices"], lines


@dataclass
class Whole:
    """Everything that came out."""

    board: Snapshot
    records: dict[str, DecisionRecord]
    answers: dict[str, Answer]
    asked_in: dict[str, str]
    """The line each answer came after."""
    hands: list[Hand] = field(default_factory=list)
    hands_down: list[str] = field(default_factory=list)
    questions: list[tuple[FinalQuestion, FinalChoice]] = field(default_factory=list)
    conversations: list[str] = field(default_factory=list)
    """When one `began` and when it was `over`, in turn."""
    files: list[str] = field(default_factory=list)
    """What's in the project's repo."""
    clips: list[str] = field(default_factory=list)


class Speech:
    """Speaks any text at once."""

    async def say(self, text: str) -> AsyncGenerator[bytes]:
        for _ in text.split():
            yield WORD


class Speaker:
    """The page in the room. What it plays takes as long as it would there, but in the meeting's time."""

    def __init__(self, line: SoundLine) -> None:
        line.on = True
        self._line = line
        self._connection = Connection()
        self._sent = 0
        self._began = 0
        self._now = 0
        self.playing: str | None = None
        """What's being heard, once all of it is here."""
        self._say(SoundHello(stream="laptop", source="page", page="page-1"))

    def _say(self, message: Pattern) -> None:
        self._line.read(self._connection, message.model_dump_json(), None)

    async def open(self) -> None:
        """What the microphone hears: nothing, all the time."""
        number = 0
        while True:
            self._line.read(self._connection, None, pack_piece(number, bytes(MICROPHONE_BYTES)))
            number += 1
            await asyncio.sleep(0.02)

    async def listen(self) -> None:
        chimes: set[str] = set()
        while (sent := await self._connection.next()) is not None:
            if isinstance(sent, bytes):
                self._sent += PIECE_MS
                continue
            match _FROM_PROGRAM.validate_json(sent):
                case Play(play=play, answer=answer):
                    self._sent, self._began = 0, self._now
                    if answer is None:
                        chimes.add(play)
                case PlaySent(play=play) if play in chimes:  # they're too short to matter here
                    self._say(Played(play=play, heard_ms=self._sent, state="finished"))
                case PlaySent(play=play):
                    self.playing = play
                case StopPlaying(play=play):
                    self.playing = None
                    self._say(Played(play=play, heard_ms=min(self._now - self._began, self._sent), state="stopped"))

    def go_on(self, now: int) -> bool:
        """It's this late in the meeting. True if something has just come to its end."""
        self._now = now
        if self.playing is None or now < self._began + self._sent:
            return False
        play, self.playing = self.playing, None
        self._say(Played(play=play, heard_ms=self._sent, state="finished"))
        return True


class Room:
    """One run of the program, where one thing happens after another."""

    def __init__(self, claude: Claude, folder: Path, repo: Path) -> None:
        self._meeting = the_meeting()
        self._voices, self._lines = heard()
        bus = self._bus = Bus()
        store = self._store = Store()
        meeting = Meeting(
            id="meeting-2026-12-03-saath-chalo",
            title=self._meeting.title,
            mode="table",
            people=self._meeting.people,
            words=self._meeting.words,
            began_at=BEGAN_AT,
            length=None,
        )
        with store.in_one_piece():
            store.save(State(), State(meeting=meeting))
            for record in earlier_records(self._meeting, BEGAN_AT):
                store.save_record(record)
        self._saver = Saver(meeting.id)
        self._messages = bus.subscribe(Pattern)
        self._engine = Engine(bus, store, load("hub", HubSettings).model_copy(update={"last_words_seconds": 0.05}))
        self._speaker = Speaker(line_of(bus))
        voice_settings = load("voice", speak.VoiceSettings)
        self._voice = speak.Voice(bus, line_of(bus), Speech(), own_words(bus), voice_settings)
        self._voice.on = True
        self._notes = follow.Notes(bus, claude, store, load("notes", follow.NotesSettings))
        self._watch = watch.Watch(bus, claude, store, load("hand", watch.HandSettings), folder)
        self._agent = called.Agent(bus, claude, store, called_settings())
        self._publisher = publisher.Publisher(bus, store, ProjectSettings(repo=str(repo), branch="main"))
        self._clips = moments.Clips(bus, store, load("moments", moments.MomentsSettings))
        self._parts: tuple[tuple[Any, tuple[type[Pattern], ...]], ...] = (
            (self._notes, follow.TAKEN),
            (self._watch, watch.TAKEN),
            (self._voice, speak.TAKEN),
            (self._agent, called.TAKEN),
            (self._clips, (RecordSaved, SoundReached)),
        )
        self._repo = repo
        self._final: set[str] = set()
        self._now = ""
        self.whole = Whole(self._engine.snapshot(), {}, {}, {})

    async def hold(self) -> Whole:
        working = (
            self._engine.run(),
            self._voice.run(),
            self._agent.run(),
            self._speaker.listen(),
            self._speaker.open(),
        )
        running = [asyncio.create_task(one) for one in (*working, self._publisher.run())]
        try:
            await self._publish(AgentChanged(at=0, state="listening"))
            named: set[str] = set()
            for at, message in self._arrives():
                if self._speaker.go_on(at):
                    await self._settle()
                if isinstance(message, Heard) and message.line.settled:
                    self._now = message.line.id
                while self._saver.reached < at:
                    self._saver.save(Piece(at=self._saver.reached, samples=SOUND))
                await self._publish(message)
                voice = message.line.speaker if isinstance(message, Heard) else None
                if voice and voice not in named:
                    named.add(voice)
                    await self._publish(NameSpeaker(request=f"name-{voice}", speaker=voice, name=self._voices[voice]))
            await self._publish(EndMeeting(request="end"))
            await self._wait_for_the_repo()
        finally:
            self._notes.close()
            self._watch.close()
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            self._saver.close()
        whole = self.whole
        whole.board, whole.records = self._engine.snapshot(), self._engine.records()
        moments_of = [record.private.moment for record in whole.records.values()]
        whole.clips = [one.clip for one in moments_of if one and one.clip and moments.clip_file(one.clip).exists()]
        self._store.close()
        return whole

    def _arrives(self) -> Iterator[tuple[int, Pattern]]:
        """What's published, and when. Each line is heard once while it's being said, and again when it's settled."""
        arrives: list[tuple[int, Pattern]] = []
        for line in self._lines:
            begun = line.model_copy(
                update={"text": line.text.split()[0], "end": (line.start + line.end) // 2, "settled": False}
            )
            if len(line.text.split()) > 1:
                arrives.append((begun.end, Heard(at=begun.end, line=begun)))
            arrives.append((line.end + SETTLES_AFTER, Heard(at=line.end + SETTLES_AFTER, line=line)))
        last = self._lines[-1].end + SILENCE
        arrives += [(at, SoundReached(at=at)) for at in range(1000, last, 1000)]
        yield from sorted(arrives, key=lambda one: one[0])

    async def _publish(self, message: Pattern) -> None:
        """Publish it, and wait until nothing more comes of it."""
        self._bus.publish(message)
        await self._settle()

    async def _settle(self) -> None:
        while True:
            for _ in range(60):  # the hub takes it
                await asyncio.sleep(0)
            if not self._messages._waiting.empty():
                await self._take(await anext(self._messages))
            elif self._voice._answers and not self._speaker.playing:
                await asyncio.sleep(0.002)
            else:
                return

    async def _take(self, message: Pattern) -> None:
        # The microphone runs in real time. On a busy machine it seems lost for a moment, and a part told so would wait
        # for the news that it's back, which only comes once that part is done.
        for part, kinds in self._parts:
            if isinstance(message, kinds) and not isinstance(message, SoundHealth):
                part.take(message)
                for busy in (self._notes, self._watch, self._agent):
                    while busy.busy:
                        await busy.settle()
                        await asyncio.sleep(0)
        match message:
            case RecordSaved():
                self._publisher.take(message.record)
            case FinalQuestionAsked(question=question):
                answer, card = right_answer(question.text, self._meeting)
                if card and answer == "final":
                    answer = "not_a_decision" if card.name in self._final else "final"
                    self._final.add(card.name)
                self.whole.questions.append((question, answer))
                by = self._meeting.people[0]
                request = f"final-{len(self.whole.questions)}"
                self._bus.publish(AnswerFinal(request=request, by=by, question=question.id, answer=answer))
            case AnswerGiven(answer=answer):
                self.whole.answers[answer.id] = answer
                self.whole.asked_in.setdefault(answer.id, self._now)
            case ConversationBegan():
                self.whole.conversations.append("began")
            case ConversationOver():
                self.whole.conversations.append("over")
            case HandUp(hand=hand):
                self.whole.hands.append(hand)
            case HandDown(because=because):
                self.whole.hands_down.append(because)

    async def _wait_for_the_repo(self) -> None:
        records = {f".buildberry/decisions/{name}.json" for name in self._store.records()}
        git = ("git", "-C", str(self._repo), "ls-tree", "-r", "--name-only", "main")
        with suppress(TimeoutError):
            async with asyncio.timeout(20):
                while not records <= {*self.whole.files}:
                    await asyncio.sleep(0.1)
                    found = await asyncio.to_thread(subprocess.run, git, capture_output=True, text=True, check=True)
                    self.whole.files = found.stdout.split()


async def play(claude: Claude, folder: Path) -> Whole:
    """`folder` is for the project's repo. The data folder has to be one that's new."""
    git = ("git", "-c", "user.name=Team", "-c", "user.email=team@example.com")
    repo, clone = folder / "project.git", folder / "project"
    (folder / "hands").mkdir()
    for command in (
        ("init", "--bare", "--initial-branch=main", str(repo)),
        ("clone", str(repo), str(clone)),
        ("-C", str(clone), "commit", "--allow-empty", "-m", "Start"),
        ("-C", str(clone), "push", "origin", "HEAD:main"),
    ):
        await asyncio.to_thread(subprocess.run, (*git, *command), check=True, capture_output=True)
    return await Room(claude, folder / "hands", repo).hold()


def replies() -> Replies:
    return Replies(HERE / "replies")


def show(whole: Whole) -> Iterator[str]:
    """Everything that came out, to read."""
    for card in whole.board.board.cards:
        gone = f" [withdrawn: {card.withdrawn}]" if card.withdrawn else ""
        yield f"{card.kind:9}{card.status or '':6}{card.owner or '':7}{card.due or '':11} {card.text}{gone}"
    for question, choice in whole.questions:
        yield f"Final? {question.text} -> {choice}"
    for name, answer in whole.answers.items():
        yield f"{whole.asked_in[name]}: {answer.question} -> {answer.text} {answer.records} {answer.voice}"
    for hand, down in zip(whole.hands, whole.hands_down, strict=False):
        yield f"Hand about {hand.record}, {down}: {hand.sentence}"
    for record in whole.records.values():
        shared = record.shared
        yield f"{shared.id}: {shared.choice} Why: {shared.why} Not: {[one.option for one in shared.rejected]}"
    yield f"conversations: {whole.conversations}"
    yield f"clips: {whole.clips}"
    yield f"files: {whole.files}"


async def main(real: bool, save: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    with TemporaryDirectory(prefix="buildberry-whole-") as folder:
        data = Path(folder) / "data"
        data.mkdir()
        (data / "money").symlink_to(Path.home() / "buildberry-data" / "money")
        os.environ["BUILDBERRY_DATA"] = str(data)
        async with Claude(settings, replies=replies(), save=save, on_trace=traces.append) as claude:
            print("\n".join(show(await play(claude, Path(folder)))))
    print(
        f"{len(traces)} calls, {sum(one.outcome != 'ok' for one in traces)} not ok, ${sum(one.usd for one in traces)}"
    )


if __name__ == "__main__":
    asyncio.run(main("--real" in sys.argv, "--save" in sys.argv))
