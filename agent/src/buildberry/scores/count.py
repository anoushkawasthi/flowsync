"""Counts one meeting: what the agent made of it, against what two people say was right.

Every number comes with the pairs it was counted from, so a person can read them and see whether they're fair.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from statistics import median
from typing import Literal

from pydantic import Field

from ..answer.write import NO_ANSWER
from ..contracts.base import Ms, Pattern
from ..contracts.events import Answer
from ..voice.timings import Timing
from .folder import ScoresSettings
from .held import AgentsCard, Held, Kind
from .match import Lines, closeness, pairs
from .sheet import Form, SheetError, Thing, clock

type Part = Literal["Talk", "Raised hand", "Calls"]

ON_THE_BOARD: dict[Kind, str] = {
    "final": "final decision",
    "idea": "idea",
    "open": "open question",
    "job": "job",
}


class Pair(Pattern):
    """One label and what the agent made of it, in words."""

    part: Part
    where: str = Field(description="Where it was in the talk.")
    right: str = Field(description="What the people say it was.")
    agent: str = Field(description="What the agent did.")
    verdict: str


class Numbers(Pattern):
    """What was counted. Numbers of several meetings can be added."""

    finals: int = 0
    finals_found: int = 0
    finals_on_board: int = Field(default=0, description="The decisions that the agent put on the board as final.")
    finals_nobody_made: int = 0
    ideas: int = 0
    ideas_found: int = 0
    ideas_called_final: int = 0
    opens: int = 0
    opens_found: int = 0
    jobs: int = 0
    jobs_found: int = 0
    jobs_on_board: int = 0
    jobs_nobody_has: int = 0
    places: int = Field(default=0, description="How often a raised hand would have helped.")
    places_missed: int = 0
    hands: int = Field(default=0, description="How often the hand went up.")
    hands_right: int = 0
    hands_wrong: int = 0
    hands_early: int = 0
    calls: int = 0
    calls_answered: int = 0
    answers: int = Field(default=0, description="The answers to something that was said, and not typed.")
    uncalled: int = 0
    waits: tuple[Ms, ...] = Field(default=(), description="From the end of each question to the start of its answer.")
    length: Ms = 0

    def __add__(self, other: "Numbers") -> "Numbers":
        return Numbers(**{name: getattr(self, name) + getattr(other, name) for name in type(self).model_fields})

    @property
    def uncalled_an_hour(self) -> float | None:
        return self.uncalled / (self.length / 3_600_000) if self.length else None

    @property
    def half_within(self) -> float | None:
        return median(self.waits) if self.waits else None


@dataclass(frozen=True)
class Counted:
    numbers: Numbers
    pairs: tuple[Pair, ...]


def count(held: Held, form: Form, settings: ScoresSettings) -> Counted:
    if form.to_settle:
        raise SheetError(f"Rows that still have a note about what's to settle: {len(form.to_settle)}.")
    if not held.lines:
        raise SheetError("What was said isn't saved any more, so nothing can be matched with it.")
    if missing := {row.id for row in form.rows} - {line.id for line in held.lines}:
        raise SheetError(f"{len(missing)} lines of the spreadsheet aren't in the meeting. It's from another one.")
    counting = _Counting(held, form, settings)
    parts = (counting.talk(), counting.hands(), counting.calls())
    return Counted(sum((numbers for numbers, _ in parts), Numbers()), tuple(pair for _, some in parts for pair in some))


class _Counting:
    def __init__(self, held: Held, form: Form, settings: ScoresSettings) -> None:
        self._held = held
        self._form = form
        self._settings = settings
        self._number = {row.id: row.number for row in form.rows}
        ends = {line.id: line.end for line in held.lines}
        self._ends = {row.number: ends[row.id] for row in form.rows}

    def _lines(self, names: tuple[str, ...]) -> Lines:
        return frozenset(self._number[name] for name in names if name in self._number)

    # Cards

    def talk(self) -> tuple[Numbers, list[Pair]]:
        things, cards = self._form.things, self._held.cards
        where_right, where = [thing.lines for thing in things], [self._lines(card.lines) for card in cards]
        found = self._found(things, cards, where_right, where)
        listed: list[tuple[int, Pair]] = []
        tally: Counter[str] = Counter()
        used = set(found.values())
        wrongly_final: dict[int, int] = {}
        for at, card in enumerate(cards):
            if at in used or card.only_asked or card.kind not in ("final", "job"):
                continue
            about = max(range(len(things)), key=lambda one: closeness(where_right[one], where[at]), default=None)
            if about is not None and not where_right[about] & where[at]:
                about = None
            kind = things[about].kind if about is not None else None
            if card.kind == "final" and about is not None and kind == "idea":
                wrongly_final[about] = at
                continue
            verdict = "nobody has to do it" if card.kind == "job" else "nobody decided it"
            right = _right(things[about]) if about is not None else "nothing"
            if kind == card.kind:
                verdict = "the same one once more"
            else:
                tally[card.kind] += 1
                verdict = f"WRONG: {verdict}"
            listed.append((min(where[at], default=0), self._pair("Talk", where[at], right, _card(card), verdict)))
        loose = pairs(
            where_right, where, lambda a, b: a not in found and b not in used and things[a].kind != cards[b].kind
        )
        for at, thing in enumerate(things):
            if at in wrongly_final:
                verdict, shown = "WRONG: called final, and it's only an idea", _card(cards[wrongly_final[at]])
            elif at not in found:
                verdict, shown = "MISSED", _card(cards[loose[at]]) if at in loose else "nothing"
            else:
                verdict, shown = "found", _card(cards[found[at]])
                if cards[found[at]].only_asked:
                    verdict = "found: it asked whether it's final, and nobody answered"
                elif not where_right[at] & where[found[at]]:
                    verdict = "found, but from lines close by: is it the same one?"
            listed.append((thing.line, self._pair("Talk", thing.lines, _right(thing), shown, verdict)))
        of_kind = Counter(thing.kind for thing in things)
        found_of = Counter(things[at].kind for at in found)
        on_board = Counter(card.kind for card in cards if not card.only_asked)
        numbers = Numbers(
            finals=of_kind["final"],
            finals_found=found_of["final"],
            finals_on_board=on_board["final"],
            finals_nobody_made=tally["final"],
            ideas=of_kind["idea"],
            ideas_found=found_of["idea"],
            ideas_called_final=len(wrongly_final),
            opens=of_kind["open"],
            opens_found=found_of["open"],
            jobs=of_kind["job"],
            jobs_found=found_of["job"],
            jobs_on_board=on_board["job"],
            jobs_nobody_has=tally["job"],
            length=self._held.length,
        )
        return numbers, [pair for _, pair in sorted(listed, key=lambda one: one[0])]

    def _found(
        self, things: list[Thing], cards: list[AgentsCard], where_right: list[Lines], where: list[Lines]
    ) -> dict[int, int]:
        """The card of each label that has one of its kind. The surest ones are looked for first."""
        found: dict[int, int] = {}

        def fits(a: int, b: int) -> bool:
            return a not in found and b not in found.values() and things[a].kind == cards[b].kind

        # An idea is first looked for among the ideas, and then among the possible answers to a question. A decision is
        # first looked for among those that people called final, and then among those that the agent asked about.
        first_choice = [not (card.option or card.only_asked) for card in cards]
        for near in (0, self._settings.near_lines):
            found.update(pairs(where_right, where, lambda a, b: first_choice[b] and fits(a, b), near))
            found.update(pairs(where_right, where, fits, near))
        return found

    # Raised hands

    def hands(self) -> tuple[Numbers, list[Pair]]:
        places, hands = self._form.places, self._held.hands
        listed: list[tuple[int, Pair]] = []
        tally: Counter[str] = Counter()
        reached: set[int] = set()
        for hand in hands:
            lines = self._lines(hand.hand.lines)
            about = max(range(len(places)), key=lambda one: closeness(places[one].lines, lines), default=None)
            if about is None or not places[about].lines & lines:
                what, verdict, right = "wrong", "WRONG: no hand was needed", "nothing"
            else:
                place, right = places[about], _place_words(places[about].words)
                reached.add(about)
                if place.noticed:
                    what, verdict = "early", "TOO EARLY: the team noticed by itself"
                elif hand.up < self._ends[place.after]:
                    what, verdict = "early", f"TOO EARLY: line {place.after} wasn't over"
                else:
                    what, verdict = "right", "right"
            tally[what] += 1
            agent = f"up at {clock(hand.up)}, {(hand.outcome or 'still up').replace('_', ' ')}: {hand.hand.sentence}"
            listed.append((hand.up, self._pair("Raised hand", lines, right, agent, verdict)))
        for at, place in enumerate(places):
            if at in reached:
                continue
            if not place.noticed:
                tally["missed"] += 1
            verdict = "fine: the team noticed by itself" if place.noticed else "MISSED"
            pair = self._pair("Raised hand", place.lines, _place_words(place.words), "no hand", verdict)
            listed.append((self._ends[place.after], pair))
        numbers = Numbers(
            places=sum(not place.noticed for place in places),
            places_missed=tally["missed"],
            hands=len(hands),
            hands_right=tally["right"],
            hands_wrong=tally["wrong"],
            hands_early=tally["early"],
        )
        return numbers, [pair for _, pair in sorted(listed, key=lambda one: one[0])]

    # Calls

    def calls(self) -> tuple[Numbers, list[Pair]]:
        wanted = [call.line for call in self._form.calls if call.answer]
        unwanted = {call.line for call in self._form.calls if not call.answer}
        heard = self._where_asked()
        asked = [(answer, line) for answer, line in heard if line is not None]
        of = pairs(
            [frozenset({line}) for line in wanted],
            [frozenset({line}) for _, line in asked],
            near=self._settings.call_lines,
        )
        answered = set(of.values())
        listed: list[tuple[int, Pair]] = []
        failed = 0
        for at, line in enumerate(wanted):
            agent, verdict = "no answer", "MISSED"
            if at in of:
                agent, verdict = self._answer(asked[of[at]][0]), "answered"
                if (heard_in := asked[of[at]][1]) in unwanted:
                    verdict = f"answered, but after line {heard_in}, which is no call: is it for this one?"
                if asked[of[at]][0].text == NO_ANSWER:
                    failed, verdict = failed + 1, "MISSED: it only said that it couldn't answer"
            listed.append((line, self._pair("Calls", frozenset({line}), self._form.text(line), agent, verdict)))
        answers = uncalled = 0
        for at, (answer, line) in enumerate(asked):
            if answer.hand and at not in answered:
                # Only a call or the button on the page brings out the sentence of a raised hand.
                verdict = "left out: its hand was called on, perhaps on the page"
            else:
                answers += 1
                if at in answered:
                    continue
                uncalled += 1
                verdict = "WRONG: nobody called it"
            right = f"no call: {self._form.text(line)}"
            listed.append((line, self._pair("Calls", frozenset({line}), right, self._answer(answer), verdict)))
        for answer, place in heard:
            if place is None:
                verdict = "left out: it was typed, or its question isn't in the talk"
                right = answer.question or ""
                listed.append((10**9, Pair(part="Calls", where="", right=right, agent=answer.text, verdict=verdict)))
        numbers = Numbers(
            calls=len(wanted),
            calls_answered=len(of) - failed,
            answers=answers,
            uncalled=uncalled,
            waits=tuple(
                wait for answer, line in heard if line is not None and (wait := self._wait(answer)) is not None
            ),
        )
        return numbers, [pair for _, pair in sorted(listed, key=lambda one: one[0])]

    def _where_asked(self) -> list[tuple[Answer, int | None]]:
        """Each answer, and the line in which it was asked for. None if that wasn't aloud.

        An answer doesn't say which line its question was in, so the question is looked for in the talk. Answers are
        given in the order of their questions. If a question was asked twice, the time of its answer decides, and
        without one the agent's name.
        """
        downs = {hand.hand.id: hand.down for hand in self._held.hands}
        called = {call.line for call in self._form.calls}
        found: list[tuple[Answer, int | None]] = []
        last = 0
        for answer in self._held.answers:
            timing = self._held.times.get(answer.id)
            if answer.hand:
                down = downs.get(answer.hand)
                before = [number for number, end in self._ends.items() if down is not None and end <= down]
                found.append((answer, max(before, default=None)))
                continue
            places = [] if timing and timing.typed else self._places_of(answer.question or "")
            places = [one for one in places if one >= last] or places
            over = self._over(timing) if timing else None
            if not places and over is not None:  # asked aloud, in words that can't be found
                places = list(self._ends)
            if not places:
                found.append((answer, None))
                continue
            if over is not None:
                last = min(places, key=lambda one: abs(self._ends[one] - over))
            else:
                last = min(places, key=lambda one: (not called & {one - 1, one, one + 1}, one))
            found.append((answer, last))
        return found

    def _over(self, timing: Timing) -> int | None:
        """When the question was over in the meeting's time. None if it was typed, or not asked in real time."""
        over = (timing.at - self._held.meeting.began_at) // timedelta(milliseconds=1)
        return over if 0 <= over <= self._held.length and not timing.typed else None

    def _places_of(self, question: str) -> list[int]:
        """Where these words end, in one line or in up to three. People may say something in between."""
        words, rows = _words(question), self._form.rows
        places = []
        for at, row in enumerate(rows):
            before = [_words(one.text) for one in rows[max(at - 2, 0) : at]]
            said = _words(row.text)
            ways = [said, *(one + said for one in before), [word for one in before for word in one] + said]
            ends_here = [_holds(way, words) for way in ways]
            if words and (ends_here[0] or (any(ends_here[1:]) and not any(_holds(one, words) for one in before))):
                places.append(row.number)
        return places

    def _wait(self, answer: Answer) -> int | None:
        """How long people waited for it. A time below zero comes from a meeting that wasn't held in real time."""
        timing = self._held.times.get(answer.id)
        if timing is None or timing.typed or timing.answer_sound is None or timing.answer_sound < 0:
            return None
        return timing.answer_sound

    def _answer(self, answer: Answer) -> str:
        wait = self._wait(answer)
        return answer.text + (f" (after {wait / 1000:.1f} s)" if wait is not None else "")

    def _pair(self, part: Part, lines: Lines, right: str, agent: str, verdict: str) -> Pair:
        times = {row.number: row.time for row in self._form.rows}
        first, last = min(lines, default=0), max(lines, default=0)
        where = "" if not lines else f"line {first}" if first == last else f"lines {first} to {last}"
        return Pair(
            part=part, where=f"{where}, {times[first]}" if where else "", right=right, agent=agent, verdict=verdict
        )


def _right(thing: Thing) -> str:
    return f"{thing.kind}{f': {thing.words}' if thing.words else ''}"


def _place_words(words: str) -> str:
    return f"a hand would help{f': {words}' if words else ''}"


def _card(card: AgentsCard) -> str:
    return f"{ON_THE_BOARD[card.kind]}: {card.text}"


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _holds(text: list[str], words: list[str]) -> bool:
    return any(text[at : at + len(words)] == words for at in range(len(text) - len(words) + 1))
