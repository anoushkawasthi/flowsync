"""Carries out what a person tells the agent to do with the board and the planning doc.

Claude says which changes an order means, and every card, step and person it names is looked up here. The steps are the
person's, because they gave the order. What the agent answers is said only after the hub has made them, and after Google
has confirmed what goes into the planning doc.
"""

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel

from ..answer.material import answered, board, talk, team
from ..answer.reply import spoken
from ..answer.write import NO_ANSWER, Asked, asked_for_claude
from ..brand import brand
from ..bus import Bus
from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.decision import DecisionRecord, SharedDecision
from ..contracts.events import (
    AnswerConflict,
    AnswerFinal,
    ConflictQuestion,
    ConflictQuestionAnswered,
    ConflictQuestionAsked,
    FinalQuestionAnswered,
    OlderDecision,
    StepMade,
)
from ..contracts.inside import StepsProposed
from ..contracts.steps import AddCard, Author, Card, CardChanges, ChangeCard, Step, StepAction, Undo
from ..hub.state import State
from ..notes.words import as_json, is_final, name_for, people_in, says, settled_already, speaker_of, still_final
from ..settings import SettingsError
from ..tracker.planning import Idea, PlanningProblem, PlanningReason, planning_of

log = logging.getLogger(__name__)

JOB = "orders"
VERSION = 4
STEPS_BEFORE = 12
DAYS_AHEAD = 14
HUB_SECONDS = 2.0
PLAN_TRIES = 2

NOT_DONE = "Yeh board pe nahi ho paya. Ek baar board pe dekh lo."
"""Said when the hub didn't make the steps."""
NOT_CLEAR = "Samajh nahi aaya ki kya badalna hai. Ek baar phir se bolo."
"""Said when an order names something that isn't there."""
ALREADY_FINAL = "Yeh pehle se final hai."
"""Said when a decision that counts says the same."""
PLANNED = "Planning doc mein daal diya."
NOT_PLANNED: dict[PlanningReason, str] = {
    "setup": "Planning doc mein nahi gaya, woh abhi set up nahi hai.",
    "script": "Planning doc mein nahi gaya, uski script update karni padegi.",
    "network": "Planning doc mein save confirm nahi hua, Google se jawab nahi aaya.",
}
"""Said when an idea didn't get into the planning doc. After `network` it may be there all the same."""
ONLY_PLANNED = "Planning doc mein daal diya, par board pe nahi ho paya."
PARTLY_PLANNED = "Planning doc mein kuch hi ideas gaye, sab nahi."
TAKES_ITS_PLACE = "Somebody told {agent} that the new decision takes its place."

type MeantFor = Literal["order", "question", "nobody"]


class _Order(BaseModel):
    kind: Literal["note", "final", "idea", "owner", "undo", "plan"]
    card: str | None
    text: str | None
    card_kind: Literal["job", "idea", "question"] | None
    owner: str | None
    due: str | None
    replaces: list[str]
    steps: list[int]


class Reply(BaseModel):
    meant_for: MeantFor
    orders: list[_Order]
    say: str


@dataclass
class Plan:
    """What an order changes. It's worked out on the board as it is when Claude has replied."""

    meant_for: MeantFor
    say: str
    actions: list[StepAction] = field(default_factory=list)
    answers: dict[str, Literal["final", "idea"]] = field(default_factory=dict)
    """Open "final, or just an idea?" questions that it answers."""
    asks: list[ConflictQuestion] = field(default_factory=list)
    """What the board has to ask before an older decision can be replaced."""
    replaces: list[str] = field(default_factory=list)
    """Questions about older decisions that it answers with `replace`. Some may be in `asks`."""
    ideas: list[Idea] = field(default_factory=list)
    """What goes into the planning doc."""
    missed: bool = False
    """Some of it names what isn't there, so `say` isn't true."""

    @property
    def changes_the_board(self) -> bool:
        return bool(self.actions or self.answers or self.replaces)


@dataclass(frozen=True)
class Order:
    """What somebody told the agent to do. Nothing of it is done yet."""

    plan: Plan | None
    """None if Claude couldn't read it."""
    author: Author


@dataclass(frozen=True)
class Done:
    meant_for: MeantFor
    say: str


async def read_order(
    claude: Claude,
    look: Callable[[], tuple[State, Mapping[str, DecisionRecord]]],
    asked: Asked,
    lines_before: int,
) -> Order:
    """Find out what this order means. `look` gives the meeting as it is now."""
    before, records = look()
    about_the_team = {name: value for name, value in team(before, records).items() if name != "records"}
    assert before.meeting is not None
    today = before.meeting.began_at.date()
    data = as_json(
        {
            **about_the_team,
            "days": [f"{today + timedelta(days=ahead):%A %Y-%m-%d}" for ahead in range(DAYS_AHEAD)],
            "board": board(before),
            "steps": _steps(before),
            "talk": talk(before, lines_before, asked.lines),
            "decided": _decided(before, records),
            "answered": answered(before),
            "asked": asked_for_claude(asked, before),
        }
    )

    def check(reply: Reply, checker: Checker) -> Plan:
        return _Reader(*look(), before, asked, checker).read(reply)

    author = _author(before, asked)
    try:
        return Order((await claude.ask(JOB, prompt(JOB, VERSION), data, reply=Reply, check=check)).value, author)
    except (ClaudeError, SettingsError) as error:
        log.warning("an order couldn't be read: %s", error)
        return Order(None, author)


async def carry_out(bus: Bus, order: Order, asked: Asked, plan_seconds: float) -> Done:
    """Do what this order says, if it's one. `plan_seconds` is how long one try to reach the planning doc may take."""
    plan = order.plan
    if plan is None:
        return Done("order", NO_ANSWER)
    if plan.meant_for != "order":
        return Done(plan.meant_for, "")
    if plan.missed:
        return Done("order", NOT_CLEAR)
    made = await _make(bus, plan, order.author, asked)
    if not plan.ideas:
        return Done("order", plan.say if made else NOT_DONE)
    problem = await _put_into_the_doc(bus, plan.ideas, plan_seconds)
    if problem is None:
        return Done("order", plan.say if made else ONLY_PLANNED)
    if not plan.changes_the_board:
        return Done("order", problem)
    board = "Board pe ho gaya, par" if made else "Board pe nahi ho paya, aur"
    return Done("order", f"{board} {problem[0].lower()}{problem[1:]}")


async def _put_into_the_doc(bus: Bus, ideas: list[Idea], seconds: float) -> str | None:
    """Put them in, and wait until Google has confirmed it. If it didn't work, this is what to say."""
    problems = await asyncio.gather(*(_put_in(bus, idea, seconds) for idea in ideas))
    reasons = [problem for problem in problems if problem]
    if not reasons:
        return None
    return NOT_PLANNED[reasons[0]] if len(reasons) == len(ideas) else PARTLY_PLANNED


async def _put_in(bus: Bus, idea: Idea, seconds: float) -> PlanningReason | None:
    """What went wrong, if anything did. The doc takes an ID only once, so a second try can't put it in twice."""
    for _ in range(PLAN_TRIES):
        try:
            async with asyncio.timeout(seconds):
                await planning_of(bus).add(idea)
            return None
        except TimeoutError:
            reason: PlanningReason = "network"
        except PlanningProblem as problem:
            reason = problem.kind
        log.warning("an idea didn't get into the planning doc: %s", reason)
        if reason != "network":
            break
    return reason


async def _make(bus: Bus, plan: Plan, author: Author, asked: Asked) -> bool:
    """Ask the hub for the steps, and wait until it has made them. False if it refuses."""
    waiting = {*plan.answers, *plan.replaces}
    lines = tuple(line.id for line in asked.lines)
    with bus.subscribe(StepMade, FinalQuestionAnswered, ConflictQuestionAnswered) as made:
        for question, choice in plan.answers.items():
            bus.publish(AnswerFinal(request=uuid4().hex, by=author.name, question=question, answer=choice))
        if plan.actions:
            bus.publish(StepsProposed(author=author, lines=lines, actions=tuple(plan.actions)))
        # The hub takes them one after the other, so the new decision is final when it's asked about.
        for asks in plan.asks:
            bus.publish(ConflictQuestionAsked(at=None, question=asks))
        for question in plan.replaces:
            bus.publish(AnswerConflict(request=uuid4().hex, by=author.name, question=question, answer="replace"))
        left = len(plan.actions)
        try:
            async with asyncio.timeout(HUB_SECONDS):
                while waiting or left:
                    message = await anext(made)
                    if isinstance(message, FinalQuestionAnswered | ConflictQuestionAnswered):
                        waiting.discard(message.question)
                    elif (
                        isinstance(message, StepMade)
                        and message.step.author == author
                        and message.step.action in plan.actions
                    ):
                        left -= 1
        except TimeoutError:
            log.warning("the hub didn't do what was ordered: %s", plan)
            return False
    return True


def _author(state: State, asked: Asked) -> Author:
    return Author(kind="person", name=speaker_of(asked.lines[-1], state) if asked.lines else None)


def _decided(state: State, records: Mapping[str, DecisionRecord]) -> list[dict[str, str]]:
    """The decisions that count now, of this meeting and of earlier ones."""
    return [
        {"id": one.id, "title": one.title, "choice": one.choice, "decided": f"{one.decided_at:%Y-%m-%d}"}
        for one in still_final(state, [record.shared for record in records.values()])
    ]


def _steps(state: State) -> list[dict[str, Any]]:
    """The last changes that people would notice, in words."""
    cards = {card.id: card for card in state.replay.board.cards}
    undone = {step.action.step for step in state.steps if isinstance(step.action, Undo)}
    seen = []
    for step in state.steps:
        if step.number not in undone and (did := _what_it_did(step, cards)):
            by = step.author.name or ("somebody" if step.author.kind == "person" else "agent")
            seen.append({"number": step.number, "by": by, **did})
    return seen[-STEPS_BEFORE:]


def _what_it_did(step: Step, cards: Mapping[str, Card]) -> dict[str, Any] | None:
    action = step.action
    match action:
        case AddCard():
            return {"did": f"added the {action.kind}", "card": action.card, "text": action.text}
        case ChangeCard():
            changes = action.changes.model_dump(mode="json")
            if changes.keys() <= {"record", "place"}:
                return None  # nobody asked for the first, and the second is only tidying up
            return {"did": "changed", "card": action.card, "to": changes}
        case Undo():
            return {"did": f"undid step {action.step}"}
        case _ if action.op == "withdraw" and action.target in cards:
            return {"did": "withdrew", "card": action.target}
        case _:
            return None


class _Reader:
    """Turns a reply into steps that fit the board."""

    def __init__(
        self,
        state: State,
        records: Mapping[str, DecisionRecord],
        before: State,
        asked: Asked,
        checker: Checker,
    ) -> None:
        self._state = state
        self._decided: dict[str, SharedDecision] = {
            one.id: one for one in still_final(state, [record.shared for record in records.values()])
        }
        self._asked = asked
        self._checker = checker
        self._cards = {card.id: card for card in state.replay.board.cards if card.withdrawn is None}
        self._ids = {card.id for card in state.replay.board.cards}
        self._questions = {question.card: question.id for question in state.questions.values()}
        self._said_again = False
        """Something was called final that a decision says already."""
        self._undoable = {str(step["number"]) for step in _steps(before)}

    def read(self, reply: Reply) -> Plan:
        plan = Plan(reply.meant_for, spoken(reply.say, self._state.meeting.words if self._state.meeting else ()))
        if reply.meant_for != "order":
            return plan
        for order in reply.orders:
            if not self._add(order, plan):
                log.info("an order names what isn't there: %s", order)
                plan.missed = True
        if self._said_again and not plan.changes_the_board:
            plan.say = f"{ALREADY_FINAL} {PLANNED}" if plan.ideas else ALREADY_FINAL
        if not plan.say:
            plan.say = "Theek hai, ho gaya." if reply.orders else NOT_CLEAR
        return plan

    def _add(self, order: _Order, plan: Plan) -> bool:
        match order.kind:
            case "note":
                return self._new(order, order.card_kind or "idea", plan)
            case "plan":
                return self._put_in_the_doc(order, plan)
            case "undo":
                steps = [step for step in order.steps if self._checker.known(str(step), self._undoable)]
                plan.actions += [Undo(step=step) for step in sorted({*steps}, reverse=True)]
                return bool(steps) and len(steps) == len(order.steps)
            case "final" if not order.replaces and self._is_settled(order):
                self._said_again = True
                return True
            case "final" | "idea" if order.card is None:
                if not self._new(order, "decision" if order.kind == "final" else "idea", plan):
                    return False
                new = plan.actions[-1]
                assert isinstance(new, AddCard)
                return order.kind == "idea" or self._replace(order.replaces, new.card, plan)
        if order.card is None or not self._checker.known(order.card, self._cards):
            return False
        card = self._cards[order.card]
        if order.kind == "owner":
            return self._change(card, plan, owner=self._person(order.owner), due=self._day(order.due, card.kind))
        if card.kind not in ("idea", "option", "decision"):
            return False
        if card.id in self._questions:
            plan.answers[self._questions[card.id]] = order.kind
        elif order.kind == "idea" and card.kind != "idea":
            plan.actions.append(ChangeCard(card=card.id, changes=CardChanges(kind="idea", parent=None)))
        elif order.kind == "final" and (card.kind, card.status) != ("decision", "final"):
            changes = CardChanges(kind="decision", status="final")
            plan.actions.append(ChangeCard(card=card.id, changes=changes))
        return order.kind == "idea" or self._replace(order.replaces, card.id, plan)

    def _is_settled(self, order: _Order) -> bool:
        """Whether a decision that counts says what this order calls final. The card it means may be that decision."""
        card = self._cards.get(order.card or "")
        text = card.text if card else order.text or ""
        return not (card and is_final(card)) and settled_already(text, self._state, self._decided.values())

    def _replace(self, older: list[str], card: str, plan: Plan) -> bool:
        """Let this card take the place of older decisions, as if the board had asked and somebody had said so."""
        found = [self._decided[one] for one in dict.fromkeys(older) if self._checker.known(one, self._decided)]
        own = self._cards[card].record if card in self._cards else None
        if len(found) != len({*older}) or own in {*older}:
            return False
        names = {one.id for one in found}
        for question in self._state.conflict_questions.values():
            if names and question.card == card:
                about = {one.record for one in question.against}
                if not about <= names:  # one answer is for all of them
                    return False
                plan.replaces.append(question.id)
                names -= about
        if names:
            reason = TAKES_ITS_PLACE.format(agent=brand().agent.name)
            against = tuple(
                OlderDecision(record=one.id, title=one.title, decided_at=one.decided_at, reason=reason)
                for one in found
                if one.id in names
            )
            plan.asks.append(ConflictQuestion(id=f"question-{uuid4().hex[:12]}", card=card, against=against))
            plan.replaces.append(plan.asks[-1].id)
        return True

    def _new(self, order: _Order, kind: Literal["job", "idea", "question", "decision"], plan: Plan) -> bool:
        text = (order.text or "").strip()
        owner = self._person(order.owner)
        if not text or (order.owner and owner is None):
            return False
        card = name_for("card", text, self._ids)
        self._ids.add(card)
        plan.actions.append(AddCard(card=card, kind=kind, text=text, owner=owner, due=self._day(order.due, kind)))
        return True

    def _put_in_the_doc(self, order: _Order, plan: Plan) -> bool:
        meeting, lines = self._state.meeting, self._asked.lines
        assert meeting is not None
        text = (order.text or "").strip()
        if not text:
            return False
        # The first line stays the same when the request is heard again. What's typed has no line, and may mean another
        # idea each time.
        request = lines[0].id if lines else f"typed-{uuid4().hex[:12]}"
        at = lines[0].start if lines else self._state.clock
        plan.ideas.append(
            Idea(
                id=f"{meeting.id}/{request}/{len(plan.ideas) + 1}",
                text=text,
                who=_author(self._state, self._asked).name,
                said_at=meeting.began_at + timedelta(milliseconds=at),
                meeting=meeting.id,
            )
        )
        return True

    def _change(self, card: Card, plan: Plan, **values: Any) -> bool:
        values = {name: value for name, value in values.items() if value is not None}
        if not values:
            return False
        if values := {name: value for name, value in values.items() if value != getattr(card, name)}:
            plan.actions.append(ChangeCard(card=card.id, changes=CardChanges(**values)))
        return True

    def _person(self, name: str | None) -> str | None:
        """A name that's known in the meeting or was said in the talk."""
        if not name or not name.strip() or says(brand().agent.name, name):
            return None
        for known in people_in(self._state):
            if known.casefold() == name.strip().casefold():
                return known
        said = [self._asked.words, *(line.text for line in self._asked.lines), *self._recent()]
        return self._checker.quote(name, *said)

    def _recent(self) -> list[str]:
        return [line["text"] for line in talk(self._state, STEPS_BEFORE)]

    def _day(self, day: str | None, kind: str) -> date | None:
        assert self._state.meeting is not None
        if not day or kind != "job":
            return None
        try:
            due = date.fromisoformat(day)
        except ValueError:
            log.info("%s isn't a day", day)
            return None
        return due if due >= self._state.meeting.began_at.date() else None
