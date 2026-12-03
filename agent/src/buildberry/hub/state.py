"""One meeting as it is now: everything a page shows."""

from dataclasses import dataclass, field, replace

from ..contracts.base import Pattern
from ..contracts.events import (
    AgentState,
    Answer,
    ConflictChoice,
    ConflictQuestion,
    FinalQuestion,
    Gap,
    Hand,
    Health,
    Line,
    Meeting,
    Snapshot,
    Speaker,
    Suggestion,
)
from ..contracts.replay import Replay
from ..contracts.steps import Step


class Switches(Pattern):
    """What somebody has switched on in this meeting."""

    paused: bool = False
    muted: bool = False
    ending: bool = False
    """Somebody ended it, and the last words are still being heard."""


class AnsweredConflict(Pattern):
    """How a conflict question was answered, to undo the whole answer at once or bring it back."""

    question: ConflictQuestion
    answer: ConflictChoice
    steps: tuple[int, ...]
    """What it did to the board. After an undo, the steps that undid it."""
    undone: bool = False


@dataclass
class State:
    """A meeting and what belongs to it, by ID. It's empty before the first meeting."""

    meeting: Meeting | None = None
    switches: Switches = field(default_factory=Switches)
    steps: list[Step] = field(default_factory=list)
    replay: Replay = field(default_factory=Replay)
    speakers: dict[str, Speaker] = field(default_factory=dict)
    named: dict[str, Speaker] = field(default_factory=dict)
    """The voices whose name a person gave."""
    lines: dict[str, Line] = field(default_factory=dict)
    gaps: dict[str, Gap] = field(default_factory=dict)
    suggestions: dict[str, Suggestion] = field(default_factory=dict)
    questions: dict[str, FinalQuestion] = field(default_factory=dict)
    """Only the open ones."""
    conflict_questions: dict[str, ConflictQuestion] = field(default_factory=dict)
    """Only the open ones."""
    answered_conflicts: dict[str, AnsweredConflict] = field(default_factory=dict)
    """By the question's ID."""
    hands: dict[str, Hand] = field(default_factory=dict)
    """The raised one, if it's up."""
    answers: dict[str, Answer] = field(default_factory=dict)
    agent: AgentState = "not_listening"
    clock: int = 0
    """How far the meeting's sound has come, as far as the messages tell."""

    def copy(self) -> "State":
        """The same meeting, to change. What's in it can't be changed itself, so it's shared."""
        same = replace(self)
        for name, value in vars(self).items():
            if isinstance(value, dict | list | Replay):
                setattr(same, name, value.copy())
        return same

    def without_talk(self) -> "State":
        """The same meeting without its lines, and without what the agent was asked and answered."""
        same = self.copy()
        same.lines, same.answers = {}, {}
        # These can still be answered, and then mustn't name a line that's gone.
        same.suggestions = {name: one.model_copy(update={"lines": ()}) for name, one in self.suggestions.items()}
        same.questions = {name: one.model_copy(update={"lines": ()}) for name, one in self.questions.items()}
        return same

    @property
    def on(self) -> bool:
        return self.meeting is not None and self.meeting.length is None

    @property
    def now(self) -> int | None:
        """The time for a message to pages."""
        return self.clock if self.on else None

    @property
    def at_rest(self) -> AgentState:
        """What the agent does while it isn't thinking or speaking."""
        if not self.on or self.switches.paused:
            return "not_listening"
        return "muted" if self.switches.muted else "listening"

    def reach(self, at: int) -> None:
        """Move the clock on. It never goes back."""
        self.clock = max(self.clock, at)
        if self.meeting is not None and self.meeting.length is not None and self.meeting.length < self.clock:
            self.meeting = self.meeting.model_copy(update={"length": self.clock})

    def snapshot(self, health: Health) -> Snapshot:
        return Snapshot(
            at=self.now,
            meeting=self.meeting,
            board=self.replay.board,
            speakers=tuple(self.speakers.values()),
            lines=tuple(self.lines.values()),
            gaps=tuple(self.gaps.values()),
            suggestions=tuple(one for one in self.suggestions.values() if one.state == "open"),
            final_questions=tuple(self.questions.values()),
            conflict_questions=tuple(self.conflict_questions.values()),
            hand=next(iter(self.hands.values()), None),
            answers=tuple(self.answers.values()),
            agent=self.agent,
            health=health,
        )
