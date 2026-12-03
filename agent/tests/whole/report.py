"""Compare a whole meeting that was held with its right answers, as a table.

    cd agent && uv run python -m tests.whole.report <folder>

The words of a card decide whether it's the right one, so the texts are there to be read as well.
"""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import av

from .meeting import RightCard, WholeMeeting, the_meeting


class Held:
    """What came out of one run."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.events = [json.loads(line) for line in (folder / "events.jsonl").read_text("utf-8").splitlines()]
        snapshot = json.loads((folder / "meeting.json").read_text("utf-8"))
        self.cards: list[dict[str, Any]] = [one for one in snapshot["board"]["cards"] if one["withdrawn"] is None]
        self.withdrawn = [one for one in snapshot["board"]["cards"] if one["withdrawn"] is not None]
        self.heard = [line for line in snapshot["lines"] if line["text"]]
        self.questions: list[dict[str, Any]] = snapshot["final_questions"]
        records = json.loads((folder / "decisions.json").read_text("utf-8"))
        self.records = {one["shared"]["id"]: one for one in records}
        self.said = {one["line"]: one for one in self.of("said")}
        self.answers: dict[str, dict[str, Any]] = {}
        for one in self.messages("answer"):
            self.answers[one["message"]["answer"]["id"]] = one["message"]["answer"]
        git = ("git", "-C", str(folder / "project.git"), "ls-tree", "-r", "--name-only", "main")
        self.files = subprocess.run(git, check=True, capture_output=True, text=True).stdout.split()

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [one for one in self.events if one["kind"] == kind]

    def messages(self, kind: str) -> list[dict[str, Any]]:
        return [one for one in self.of("page") if one["message"]["type"] == kind]

    def ended(self, line: str) -> int:
        """When somebody had said this, in the time of the log."""
        meeting = json.loads((Path(__file__).parent / "meeting.times.json").read_text("utf-8"))
        start, end = meeting[line]
        said: int = self.said[line]["start"]
        return said + end - start


def cards(held: Held, meeting: WholeMeeting) -> Iterator[tuple[str, str, str]]:
    taken: set[str] = set()
    for right in meeting.answers.cards:
        same = [one for one in held.cards if _is(right, one) and one["id"] not in taken]
        of_kind = [one for one in same if one["kind"] == right.kind]
        if not of_kind:
            yield f"{right.kind}: {right.text}", f"MISSING. {_list(same)}", ""
            continue
        one = of_kind[0]
        taken.add(one["id"])
        wrong = []
        if right.owner != one["owner"]:
            wrong.append(f"the owner is {one['owner']}")
        if right.kind == "question" and one["status"] != "open":
            wrong.append(f"it's {one['status']}")
        if right.kind == "decision":
            wrong += list(_record(held, right, one))
        if len(of_kind) > 1:
            wrong.append(f"also: {_list(of_kind[1:])}")
        due = f", due {one['due']}" if one["due"] else ""
        yield f"{right.kind}: {right.text}", one["text"] + due, "; ".join(wrong) or "has its words"
    for one in held.cards:
        if one["id"] not in taken and one["kind"] in ("decision", "idea", "question", "job"):
            yield "nothing", f"{one['kind']} ({one['status']}): {one['text']}", "extra"


def _record(held: Held, right: RightCard, card: dict[str, Any]) -> Iterator[str]:
    record = held.records.get(card["record"] or "")
    if record is None:
        yield "it has no record"
        return
    shared, moment = record["shared"], record["private"]["moment"]
    rejected = [one["option"] for one in shared["rejected"]]
    yield f"why: {shared['why'] or 'NOTHING'}"
    yield f"rejected: {', '.join(rejected) or 'nothing'} (right: {', '.join(right.rejected) or 'nothing'})"
    if right.only_while or shared["conditions"]:
        yield f"only while: {'; '.join(one['text'] for one in shared['conditions']) or 'NOTHING'}"
    clip = held.folder / f"{shared['id']}.clip"
    if clip.exists():
        with av.open(str(clip)) as file:
            yield f"clip of {(file.duration or 0) / 1e6:.0f} s, with “{moment['words']}”"
    else:
        yield f"NO CLIP: {moment and moment['no_clip']}"
    yield "file in the repo" if f".buildberry/decisions/{shared['id']}.json" in held.files else "NO FILE in the repo"


def _is(right: RightCard, card: dict[str, Any]) -> bool:
    return any(word in card["text"].lower() for word in right.words)


def _list(some: list[dict[str, Any]]) -> str:
    return "; ".join(f"{one['kind']}: {one['text']}" for one in some)


def calls(held: Held, meeting: WholeMeeting) -> Iterator[tuple[str, ...]]:
    """Each call, what was answered, and the seconds from its last word to the first sound and to the answer."""
    begun = {one["answer"]: one["ms"] for one in held.of("voice_begins") if one["answer"]}
    clips = [one["ms"] for one in held.of("voice_begins") if not one["answer"]]
    first_seen: dict[str, int] = {}
    for one in held.messages("answer"):
        first_seen.setdefault(one["message"]["answer"]["id"], one["ms"])
    names = [line.id for line in meeting.lines]
    asked = [(call.line, call.right, call.says) for call in meeting.answers.calls]
    asked.append((meeting.answers.hand.called_on, meeting.answers.hand.right, meeting.answers.hand.says))
    for line, right, says in sorted(asked, key=lambda one: names.index(one[0])):
        text = next(one.text for one in meeting.lines if one.id == line)
        if line not in held.said:
            yield text, right, "NOT ASKED", "", "", ""
            continue
        over = held.ended(line)
        later = [held.said[name]["start"] for name in names[names.index(line) + 1 :] if name in held.said]
        until = later[0] if later else over + 60_000
        mine = [name for name, at in first_seen.items() if held.said[line]["start"] < at < until + 2500]
        if not mine:
            yield text, right, "NO ANSWER", "", "", ""
            continue
        answer = held.answers[mine[0]]
        sound = begun.get(mine[0])
        waiting = [at for at in clips if over - 500 < at < (sound or over + 20_000)]
        good = any(word.lower() in answer["text"].lower() for word in says)
        more = f" AND {len(mine) - 1} MORE" if len(mine) > 1 else ""
        yield (
            text,
            right,
            ("" if good else "WRONG? ") + answer["text"] + more + f" [{', '.join(answer['records'])}]",
            f"{(min([*waiting, sound or over]) - over) / 1000:.1f}" if sound else "",
            f"{(sound - over) / 1000:.1f}" if sound else "no voice",
            answer["voice"],
        )


def _table(head: tuple[str, ...], rows: Iterator[tuple[str, ...]]) -> Iterator[str]:
    yield f"| {' | '.join(head)} |"
    yield "|" + "---|" * len(head)
    for row in rows:
        yield f"| {' | '.join(cell.replace('|', '/') for cell in row)} |"


def report(folder: Path) -> Iterator[str]:
    meeting, held = the_meeting(), Held(folder)
    yield from _table(("Right answer", "On the board", ""), cards(held, meeting))
    yield ""
    yield from _table(("Said", "Right", "Answered", "First sound, s", "Answer, s", "Voice"), calls(held, meeting))
    yield ""
    late = [held.ended(line) for line in meeting.answers.hand.lines if line in held.said]
    for one in held.messages("hand_up"):
        hand = one["message"]["hand"]
        after = (one["ms"] - late[-1]) / 1000
        yield f"Hand: {after:.1f} s after it was said, about {hand['record']}: {hand['sentence']}"
    if not held.messages("hand_up"):
        yield "NO HAND"
    for one in held.messages("hand_down"):
        yield f"Hand down: {one['message']['because']}"
    answered = {one["question"]: one for one in held.of("asked") if one["type"] == "answer_final"}
    for one in held.messages("final_question"):
        question = one["message"]["question"]
        choice = answered[question["id"]]["answer"] if question["id"] in answered else "nothing"
        last = next((line for line in held.heard if line["id"] == question["lines"][-1]), None)
        text = last["text"] if last else "?"
        yield f"Final? {question['text']} -> {choice} (after “{text}”)"
    if held.questions:
        yield f"STILL ASKED: {held.questions}"
    yield f"Withdrawn: {'; '.join(one['text'] + ' (' + str(one['withdrawn']) + ')' for one in held.withdrawn)}"
    yield f"Files: {', '.join(held.files)}"
    yield ""
    yield from _services(held)
    yield from _spent(folder)


def _services(held: Held) -> Iterator[str]:
    before: dict[str, Any] = {}
    for one in held.of("health"):
        for name, (state, note) in one["services"].items():
            if before.get(name) != (state, note) and state != "ok":
                yield f"{one['ms'] / 1000:.0f} s: {name} is {state}. {note}"
            before[name] = (state, note)


def _spent(folder: Path) -> Iterator[str]:
    by_job: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in (folder / "data" / "traces").rglob("*.jsonl"):
        for line in path.read_text("utf-8").splitlines():
            trace = json.loads(line)
            by_job[trace["job"]].append(trace)
    total = 0.0
    for job, traces in sorted(by_job.items()):
        times = sorted(trace["ms"] for trace in traces)
        usd = sum(trace["usd"] for trace in traces)
        total += usd
        outcomes = dict(Counter(trace["outcome"] for trace in traces))
        yield (
            f"{job}: {len(traces)} calls, median {times[len(times) // 2] / 1000:.1f} s, longest "
            f"{times[-1] / 1000:.1f} s, ${usd:.3f}, {outcomes}"
        )
    yield f"Claude: ${total:.3f}"


if __name__ == "__main__":
    print("\n".join(report(Path(sys.argv[1]))))
