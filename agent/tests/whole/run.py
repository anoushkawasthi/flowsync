"""Hold the whole meeting with the real program and the real services. It's paid for, so no test does this.

    cd agent && uv run python -m tests.whole.run <folder>

It starts `buildberry start` with a data folder of its own in `<folder>`, and a bare repo next to it for the decisions.
Then it does what the page and the people do: it sends the sound of the microphone as it's spoken, plays the agent's
voice and says how much was heard, answers "Final?", and calls on the hand by voice. Everything that came out is written
into `<folder>`, and `python -m tests.whole.report <folder>` compares it with the right answers.

The port is BUILDBERRY_HUB_PORT, or 20400. The keys are read by the program itself.
"""

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import wave
from contextlib import closing, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import av
import numpy as np
from numpy.typing import NDArray
from websockets.asyncio.client import ClientConnection, connect

from buildberry.contracts.decision import DecisionRecord, PrivateDecision, RejectedOption, SharedDecision
from buildberry.contracts.sound import MICROPHONE_RATE, PIECE_MS, VOICE_BYTES, VOICE_RATE, pack_piece, unpack_piece
from buildberry.hub.store import Store

from .meeting import SOUND, TIMES, RightCard, SpokenLine, WholeMeeting, the_meeting

PORT = int(os.environ.get("BUILDBERRY_HUB_PORT", "20400"))
PIECE = MICROPHONE_RATE * PIECE_MS // 1000
ECHO, ECHO_SECONDS = 0.1, 0.06
"""How much of the agent's voice gets back into the microphone, and how much later. A browser takes out most of it."""
THINKS_SECONDS = 3.0
"""How long a person takes to answer "Final?"."""
NO_ANSWER_SECONDS = 15.0
NO_HAND_SECONDS = 45.0
WAITED_AT_THE_END = 12.0

type Samples = NDArray[np.int16]


def earlier_records(meeting: WholeMeeting) -> list[DecisionRecord]:
    """What was decided three weeks ago."""
    return [
        DecisionRecord(
            shared=SharedDecision(
                id=one.id,
                title=one.title,
                choice=one.choice,
                why=one.why,
                rejected=tuple(RejectedOption(option=other.option, why=other.why) for other in one.rejected),
                status="final",
                decided_at=datetime.now(UTC) - timedelta(days=21),
                meeting_id="meeting-earlier",
            ),
            private=PrivateDecision(moment=None),
        )
        for one in meeting.earlier
    ]


def spoken_lines() -> dict[str, Samples]:
    """The sound of each line, as a microphone gives it."""
    with av.open(str(SOUND)) as file:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=MICROPHONE_RATE)
        frames = [one.to_ndarray()[0] for frame in file.decode(audio=0) for one in resampler.resample(frame)]
    whole = np.concatenate(frames)
    times: dict[str, tuple[int, int]] = json.loads(TIMES.read_text(encoding="utf-8"))
    ms = MICROPHONE_RATE // 1000
    return {name: whole[start * ms : end * ms] for name, (start, end) in times.items()}


def right_answer(text: str, meeting: WholeMeeting) -> tuple[str, RightCard | None]:
    """What a person taps when the board asks this, and which card of the right answers it's about."""
    said = text.lower()
    for card in meeting.answers.cards:
        if card.kind in ("decision", "idea") and any(word in said for word in card.words):
            if "number" in said and card.kind == "decision" and "phone" in said:
                break
            return ("final" if card.kind == "decision" else "idea"), card
    return "not_a_decision", None


@dataclass
class _Playing:
    play: str
    answer: str | None
    samples: bytearray = field(default_factory=bytearray)
    whole: bool = False
    began: float | None = None
    stopped: bool = False

    def heard_ms(self, now: float) -> int:
        if self.began is None:
            return 0
        return min(max(round((now - self.began) * 1000), 0), len(self.samples) * 1000 // (VOICE_RATE * 2))


class Room:
    """The people, their microphone and their speaker."""

    def __init__(self, folder: Path, meeting: WholeMeeting) -> None:
        self._folder = folder
        self._meeting = meeting
        self._sound = spoken_lines()
        self._log = (folder / "events.jsonl").open("w", encoding="utf-8")
        self.began = 0.0
        self._said: dict[str, tuple[int, int]] = {}
        """When each line was said, in milliseconds since the microphone was opened."""
        self._to_say: asyncio.Queue[tuple[SpokenLine, asyncio.Event]] = asyncio.Queue()
        self._playing: _Playing | None = None
        self._plays: list[dict[str, Any]] = []
        self._answers: dict[str, dict[str, Any]] = {}
        self._hand = asyncio.Event()
        self._hands = 0
        self._named: set[str] = set()
        self._final: set[str] = set()
        self.over = asyncio.Event()
        self._people: list[Samples] = []
        self._agent = np.zeros(0, np.int16)
        self._tasks: set[asyncio.Task[None]] = set()
        self._requests = 0

    def log(self, kind: str, **values: Any) -> None:
        at = round((time.monotonic() - self.began) * 1000) if self.began else 0
        self._log.write(json.dumps({"ms": at, "kind": kind, **values}, ensure_ascii=False) + "\n")
        self._log.flush()

    # The board

    async def ask(self, page: ClientConnection, kind: str, **values: Any) -> None:
        self._requests += 1
        self.log("asked", type=kind, **values)
        await page.send(json.dumps({"type": kind, "request": f"run-{self._requests}", **values}))

    async def follow(self, page: ClientConnection) -> None:
        async for text in page:
            message = json.loads(text)
            kind = message["type"]
            if kind != "health":
                self.log("page", message=message)
            match kind:
                case "health":
                    now = {one["name"]: (one["state"], one["note"]) for one in message["services"]}
                    self.log("health", services=now, sound=message["sound"]["state"])
                case "refused":
                    print(f"REFUSED: {message['message']}", flush=True)
                case "hand_up":
                    print(f"   HAND: {message['hand']['sentence']}", flush=True)
                    self._hands += 1
                    self._hand.set()
                case "answer":
                    answer = message["answer"]
                    self._answers[answer["id"]] = answer
                    if answer["voice"] in ("finished", "cut_off", "off"):
                        print(f"   AGENT ({answer['voice']}): {answer['text']}", flush=True)
                case "final_question":
                    self._later(self._decide(page, message["question"]))
                case "heard" if message["line"]["settled"]:
                    self._later(self._name(page, message["line"]))
                case "snapshot" if (message["meeting"] or {}).get("length") is not None:
                    self.over.set()

    def _later(self, work: Any) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _decide(self, page: ClientConnection, question: dict[str, Any]) -> None:
        answer, card = right_answer(question["text"], self._meeting)
        if card and answer == "final" and card.name in self._final:
            answer = "not_a_decision"
        elif card and answer == "final":
            self._final.add(card.name)
        print(f"   FINAL? {question['text']} -> {answer}", flush=True)
        await asyncio.sleep(THINKS_SECONDS)
        await self.ask(page, "answer_final", by=self._meeting.people[0], question=question["id"], answer=answer)

    async def _name(self, page: ClientConnection, line: dict[str, Any]) -> None:
        """Somebody says once whose voice it is."""
        who = self._who_said(line["start"], line["end"])
        if line["speaker"] and who and line["speaker"] not in self._named:
            self._named.add(line["speaker"])
            await asyncio.sleep(4)
            await self.ask(page, "name_speaker", speaker=line["speaker"], name=who)

    def _who_said(self, start: int, end: int) -> str | None:
        shared = {name: min(end, until) - max(start, at) for name, (at, until) in self._said.items()}
        if not shared or max(shared.values()) <= 0:
            return None
        best = max(shared, key=lambda name: shared[name])
        return next(line.who for line in self._meeting.lines if line.id == best)

    # The microphone and the speaker

    async def speak(self, socket: ClientConnection) -> None:
        """Send the sound of the room, 20 ms at a time, for as long as the meeting is on."""
        noise = np.random.default_rng(1)
        number, saying, at, done = 0, None, 0, asyncio.Event()
        self.began = time.monotonic()
        line = None
        while not self.over.is_set():
            if saying is None and not self._to_say.empty():
                line, done = self._to_say.get_nowait()
                saying, at = self._sound[line.id], 0
                self._said[line.id] = (number * PIECE_MS, number * PIECE_MS + len(saying) // 16)
                self.log("said", line=line.id, who=line.who, text=line.text, start=self._said[line.id][0])
                print(f"{number / 50:6.1f} {line.who}: {line.text}", flush=True)
            piece = noise.normal(0, 12, PIECE).astype(np.int16)
            if saying is not None:
                part = saying[at : at + PIECE]
                piece[: len(part)] += part
                at += PIECE
                if at >= len(saying):
                    saying = None
                    done.set()
            piece += self._echo()
            self._people.append(piece)
            with suppress(Exception):
                await socket.send(pack_piece(number, piece.tobytes()))
            number += 1
            await asyncio.sleep(max(self.began + number * PIECE_MS / 1000 - time.monotonic(), 0))

    def _echo(self) -> Samples:
        """20 ms of what came out of the speaker just before."""
        echo = np.zeros(PIECE, np.int16)
        if self._playing and self._playing.began is not None:
            start = round((time.monotonic() - ECHO_SECONDS - self._playing.began) * VOICE_RATE)
            if start >= 0:
                heard = np.frombuffer(bytes(self._playing.samples[start * 2 : start * 2 + VOICE_BYTES]), np.int16)
                heard = np.delete(heard, np.s_[2::3])[:PIECE]  # 24,000 to 16,000
                echo[: len(heard)] = heard * ECHO
        return echo

    async def listen(self, socket: ClientConnection) -> None:
        async for message in socket:
            if isinstance(message, bytes):
                if self._playing:
                    self._playing.samples += unpack_piece(message, size=VOICE_BYTES)[1]
                    if self._playing.began is None:
                        self._playing.began = time.monotonic() + 0.1  # what a page keeps in hand
                        self.log("voice_begins", play=self._playing.play, answer=self._playing.answer)
                continue
            said = json.loads(message)
            match said["type"]:
                case "play":
                    if self._playing:
                        await self._report(socket, self._playing, "finished")
                    self._playing = _Playing(said["play"], said["answer"])
                case "play_sent" if self._playing and self._playing.play == said["play"]:
                    self._playing.whole = True
                case "stop_playing":
                    self.log("told_to_stop", play=said["play"])
                    if self._playing and self._playing.play == said["play"]:
                        await self._report(socket, self._playing, "stopped")
                case "sound_closed":
                    self.log("sound_closed", because=said["because"])
                    if not self.over.is_set() and said["because"] != "meeting_ended":
                        raise SystemExit(f"the program closed the sound: {said['message']}")

    async def play(self, socket: ClientConnection) -> None:
        while True:
            await asyncio.sleep(0.1)
            if playing := self._playing:
                heard = playing.heard_ms(time.monotonic())
                over = playing.whole and heard * VOICE_RATE * 2 // 1000 >= len(playing.samples) - VOICE_BYTES
                await self._report(socket, playing, "finished" if over else "playing")

    async def _report(self, socket: ClientConnection, playing: _Playing, state: str) -> None:
        heard = playing.heard_ms(time.monotonic())
        await socket.send(json.dumps({"type": "played", "play": playing.play, "heard_ms": heard, "state": state}))
        if state != "playing" and self._playing is playing:
            self._playing = None
            self.log("voice_ends", play=playing.play, answer=playing.answer, heard=heard, how=state)
            if playing.began is not None:
                start = round((playing.began - self.began) * VOICE_RATE)
                samples = np.frombuffer(bytes(playing.samples), np.int16)[: heard * VOICE_RATE // 1000]
                missing = start + len(samples) - len(self._agent)
                self._agent = np.pad(self._agent, (0, max(missing, 0)))
                self._agent[start : start + len(samples)] = samples

    # The people

    async def hold(self) -> None:
        """Say every line when its moment has come."""
        answered: set[str] = set()
        hand_came = True
        skipped = False
        for line in self._meeting.lines:
            if line.when == "hand":
                hand_came = await _until(self._hand.is_set, NO_HAND_SECONDS)
                if not hand_came:
                    self.log("no_hand")
                    print("   NO HAND", flush=True)
            if line.when == "answered":
                if not skipped and not await _until(partial(self._fresh, answered), NO_ANSWER_SECONDS):
                    self.log("no_answer", before=line.id)
                    print("   NO ANSWER", flush=True)
            elif line.when == "speaking":
                await _until(lambda: self._playing is not None and self._playing.answer is not None, NO_ANSWER_SECONDS)
            elif line.when == "silent":
                await _until(lambda: self._playing is None, NO_ANSWER_SECONDS)
            answered = {name for name, answer in self._answers.items() if answer["voice"] in _OVER}
            # Nobody calls on a hand that isn't up, or speaks about what it would have said.
            skipped = not hand_came and line.id in self._about_the_hand()
            if skipped:
                continue
            await asyncio.sleep(line.wait / 1000)
            done = asyncio.Event()
            self._to_say.put_nowait((line, done))
            await done.wait()

    def _fresh(self, answered: set[str]) -> bool:
        over = {name for name, answer in self._answers.items() if answer["voice"] in _OVER}
        return bool(over - answered) and self._playing is None

    def _about_the_hand(self) -> set[str]:
        names = [line.id for line in self._meeting.lines]
        first = names.index(self._meeting.answers.hand.called_on)
        return set(names[first : first + 3])

    def keep_sound(self) -> None:
        """What was heard in the room: the people on the left, the agent on the right."""
        people = np.concatenate(self._people)
        people = people.repeat(3)[::2]  # 16,000 to 24,000, good enough to listen to
        length = max(len(people), len(self._agent))
        both = np.zeros((length, 2), np.int16)
        both[: len(people), 0] = people
        both[: len(self._agent), 1] = self._agent
        with wave.open(str(self._folder / "room.wav"), "wb") as file:
            file.setnchannels(2)
            file.setsampwidth(2)
            file.setframerate(VOICE_RATE)
            file.writeframes(both.tobytes())


_OVER = ("finished", "cut_off", "off")


async def _until(right: Any, seconds: float) -> bool:
    with suppress(TimeoutError):
        async with asyncio.timeout(seconds):
            while not right():  # noqa: ASYNC110
                await asyncio.sleep(0.05)
            return True
    return False


def _get(path: str) -> bytes:
    with urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10) as answer:
        content: bytes = answer.read()
        return content


async def _open(path: str) -> ClientConnection:
    async with asyncio.timeout(60):
        while True:
            try:
                return await connect(f"ws://127.0.0.1:{PORT}{path}", max_size=None)
            except OSError:
                await asyncio.sleep(0.2)


def _git(*arguments: str) -> None:
    who = ("-c", "user.name=Team", "-c", "user.email=team@example.com")
    subprocess.run(["git", *who, *arguments], check=True, capture_output=True)


def prepare(folder: Path, meeting: WholeMeeting) -> dict[str, str]:
    """The data folder with the decisions of the meeting before, and the project's repo."""
    data, repo = folder / "data", folder / "project.git"
    data.mkdir(parents=True)
    home = Path.home() / "buildberry-data"
    (data / "money").symlink_to(home / "money")  # the limit counts this money too
    if (home / "voices").exists():
        shutil.copytree(home / "voices", data / "voices")
    _git("init", "--bare", "--initial-branch=main", str(repo))
    with_a_file = folder / "project"
    _git("clone", str(repo), str(with_a_file))
    (with_a_file / "README.md").write_text("# Saath Chalo\n", encoding="utf-8")
    _git("-C", str(with_a_file), "add", ".")
    _git("-C", str(with_a_file), "commit", "-m", "Start")
    _git("-C", str(with_a_file), "push", "origin", "HEAD:main")
    environment = {
        **os.environ,
        "BUILDBERRY_DATA": str(data),
        "BUILDBERRY_HUB_PORT": str(PORT),
        "BUILDBERRY_PROJECT_REPO": str(repo),
    }
    os.environ["BUILDBERRY_DATA"] = str(data)
    with closing(Store()) as store, store.in_one_piece():
        for record in earlier_records(meeting):
            store.save_record(record)
    return environment


async def main(folder: Path) -> None:
    meeting = the_meeting()
    environment = prepare(folder, meeting)
    with (folder / "program.log").open("wb") as output:
        command = (sys.executable, "-m", "buildberry.cli", "start")
        program = subprocess.Popen(command, env=environment, stdout=output, stderr=output)  # noqa: ASYNC220
        try:
            await _hold(folder, meeting)
        finally:
            program.send_signal(signal.SIGINT)
            program.wait(timeout=20)


async def _hold(folder: Path, meeting: WholeMeeting) -> None:
    room = Room(folder, meeting)
    page = await _open("/api/live")
    hello = json.loads(await page.recv())
    sound = await _open("/api/sound")
    stream = {"stream": f"run-{time.time():.0f}", "source": "page", "page": hello["page"], "take_over": False}
    await sound.send(json.dumps({"type": "sound_hello", **stream}))
    tasks = [asyncio.create_task(one) for one in (room.follow(page), room.listen(sound), room.play(sound))]
    tasks.append(asyncio.create_task(room.speak(sound)))
    await asyncio.sleep(1)
    asked = {"mode": "table", "title": meeting.title, "people": meeting.people, "words": meeting.words}
    await room.ask(page, "start_meeting", **asked, everyone_agreed=True)
    await asyncio.sleep(3)
    await room.hold()
    await asyncio.sleep(WAITED_AT_THE_END)
    await room.ask(page, "end_meeting")
    with suppress(TimeoutError):
        await asyncio.wait_for(room.over.wait(), 30)
    await asyncio.sleep(25)  # the last records, their clips and their files
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    name = json.loads(await asyncio.to_thread(_get, "/api/meetings"))[0]["id"]
    for path, file in ((f"/api/meetings/{name}", "meeting.json"), ("/api/decisions", "decisions.json")):
        content = await asyncio.to_thread(_get, path)
        (folder / file).write_bytes(content)
        if file == "decisions.json":
            for record in json.loads(content):
                moment = (record["private"] or {}).get("moment")
                if moment and moment["clip"]:
                    sound_of_it = await asyncio.to_thread(_get, f"/api/clips/{moment['clip']}")
                    (folder / f"{record['shared']['id']}.clip").write_bytes(sound_of_it)
    room.keep_sound()
    await page.close()
    await sound.close()


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve()))
