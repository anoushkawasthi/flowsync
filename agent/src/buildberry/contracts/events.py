"""The messages between the program and the pages that show the board.

They travel as JSON text over one websocket per page. `ToPage` is everything the program sends and `FromPage` is
everything a page sends. Sound has its own connection, described in `sound.py`.

- After connecting, a page gets `hello` and then `snapshot`. It gets a new `snapshot` whenever it has to start
  over, such as after a lost connection or when a meeting starts. Everything else is a change to the last one.
- Something that comes again with an ID the page already has takes the place of the earlier one.
- A page only asks. What it asked for shows up as an event on every page, or as `refused` on that page alone.
"""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import (
    AnswerId,
    CardId,
    ClipId,
    DecisionId,
    HandId,
    LineId,
    MeetingId,
    Ms,
    PageId,
    Pattern,
    QuestionId,
    RequestId,
    SpeakerId,
    SuggestionId,
    Text,
    When,
)
from .steps import Board, Card, CardLink, RefusedBecause, Step, StepAction

# What the messages carry


type MeetingMode = Annotated[
    Literal["table", "meet", "recording"],
    Field(
        description="`table`: a page in the room is the microphone and speaker. `meet`: a Google Meet call. "
        "`recording`: a saved sound file, played in as if it were live."
    ),
]


class Meeting(Pattern):
    """One meeting. It stays on the server."""

    id: MeetingId
    title: Text
    mode: MeetingMode
    people: tuple[Text, ...] = Field(description="The names of who is there, as typed at the start.")
    words: tuple[Text, ...] = Field(
        description="Words the hearing service should expect, such as `Postgres`. Names are added to them."
    )
    began_at: When = Field(
        description="The calendar time of 0 ms. Only for showing a date: everything else counts from 0."
    )
    length: Ms | None = Field(description="How long it lasted, or null while it's on.")


class Speaker(Pattern):
    """One voice in the meeting."""

    id: SpeakerId
    name: str | None = Field(description="Null until somebody says who it is.")


class Line(Pattern):
    """One line of talk."""

    id: LineId
    speaker: SpeakerId | None = Field(description="Null if the hearing service can't tell voices apart.")
    text: str = Field(
        description="What was heard, always in English letters. Hindi is spelled the way people type it, such as "
        "`Haan, woh karna zaroori hai`."
    )
    start: Ms
    end: Ms = Field(description="When it ended, or how far it has been heard while it isn't settled.")
    settled: bool = Field(
        description="False while the words may still change. Only settled lines are used for cards, quotes and clips."
    )

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> Self:
        if self.end < self.start:
            raise ValueError("a line can't end before it starts")
        return self


class Gap(Pattern):
    """A stretch of the meeting whose sound was lost, such as after a long time offline."""

    start: Ms
    end: Ms


class Suggestion(Pattern):
    """A step the agent would make if a person hadn't edited that card. A person takes it or lets it go."""

    id: SuggestionId
    at: Ms
    action: StepAction
    lines: tuple[LineId, ...] = Field(description="The lines of talk it came from.")
    state: Literal["open", "taken", "dismissed"]


class FinalQuestion(Pattern):
    """Something sounded decided, so the board asks whether it's final."""

    id: QuestionId
    card: CardId = Field(description="The idea or option it's about.")
    text: Text = Field(description="What would be settled, in one sentence.")
    lines: tuple[LineId, ...] = Field(description="The lines that made it sound decided.")


type FinalChoice = Annotated[
    Literal["final", "idea", "not_a_decision"],
    Field(
        description="`final`: the card becomes a final decision and gets a record. `idea`: it stays what it is. "
        "`not_a_decision`: the card is withdrawn."
    ),
]


class OlderDecision(Pattern):
    """A final decision that a newer one doesn't go together with."""

    record: DecisionId = Field(description="Its record. A card on the board that stands for it has the same one.")
    title: Text
    decided_at: When = Field(description="When the team decided it.")
    reason: Text = Field(description="Why the two don't go together, in one or two sentences.")


class ConflictQuestion(Pattern):
    """Somebody made a decision final that goes against an older one, so the board asks what to do."""

    id: QuestionId
    card: CardId = Field(description="The decision that was just made final.")
    against: tuple[OlderDecision, ...] = Field(
        min_length=1, description="The older decisions it goes against. One answer is for all of them."
    )


type ConflictChoice = Annotated[
    Literal["replace", "keep_both", "cancel"],
    Field(
        description="`replace`: the new decision takes the place of the older ones. `keep_both`: all of them stay "
        "final, and their records name each other. `cancel`: the new card goes back to what it was before it was "
        "made final."
    ),
]


type HandReason = Annotated[
    Literal["against_a_decision", "no_owner", "left_open"],
    Field(
        description="`against_a_decision`: the talk goes against a final decision. `no_owner`: something "
        "final has nobody looking after it. `left_open`: a question was dropped without an answer."
    ),
]


class Hand(Pattern):
    """The agent's raised hand. It says nothing until somebody calls on it."""

    id: HandId
    reason: HandReason
    record: DecisionId | None = Field(description="The decision it's about, if it has a record.")
    card: CardId | None = Field(description="The card it's about, if it's on the board.")
    sentence: Text = Field(description="The one sentence it would say.")
    lines: tuple[LineId, ...] = Field(description="The lines of talk that raised it.")

    @model_validator(mode="after")
    def _is_about_something(self) -> Self:
        if self.record is None and self.card is None:
            raise ValueError("a hand is about a decision record, a card, or both")
        if self.reason == "against_a_decision" and self.record is None:
            raise ValueError("a hand about a past decision names its record")
        return self


class Answer(Pattern):
    """Something the agent answers. It's shown on the board, and spoken if its voice is on."""

    id: AnswerId
    question: str | None = Field(description="What it was asked, or null when it was called on for its hand.")
    hand: HandId | None = Field(description="The hand it was called on for, if that's why it speaks.")
    text: Text = Field(description="The whole answer as written.")
    records: tuple[DecisionId, ...] = Field(
        description="The decision records it rests on. Every one exists. Empty when there's no record, and "
        "the answer then says so."
    )
    clip: ClipId | None = Field(description="A voice clip to play with it.")
    voice: Literal["off", "waiting", "speaking", "finished", "cut_off"] = Field(
        description="`off`: only written, because the voice is muted or not working. `waiting`: about to be "
        "spoken. `cut_off`: somebody stopped it."
    )
    said: str = Field(
        description="The part of it people really heard, as reported by what played it. This is what the "
        "agent remembers having said."
    )

    @model_validator(mode="after")
    def _has_a_reason(self) -> Self:
        if (self.question is None) == (self.hand is None):
            raise ValueError("an answer is to a question or for a hand, and never both")
        return self


type AgentState = Annotated[
    Literal["not_listening", "listening", "thinking", "speaking", "muted"],
    Field(description="`not_listening`: no meeting, or listening is paused. `muted`: it listens silently."),
]


type Feature = Annotated[
    Literal[
        "table",
        "meet",
        "recordings",
        "final_question",
        "conflict_question",
        "ask",
        "hand",
        "voice",
        "clips",
        "publish",
        "screens",
    ],
    Field(
        description="Something this program can do now. `table`, `meet` and `recordings` are ways to start a "
        "meeting. `conflict_question`: it asks what to do when a new final decision goes against an older one. "
        "`ask`: it can be asked things. `voice`: it can speak. `clips`: decisions can be heard. "
        "`publish`: final decisions are saved to the project's repo. `screens`: a card can have a picture of the "
        "screen that was shared in a Google Meet call when it was said."
    ),
]


class SoundHealth(Pattern):
    """How the meeting's sound is arriving."""

    state: Literal["off", "connected", "reconnecting", "catching_up"] = Field(
        description="`off`: no microphone is open. `reconnecting`: the line is down, and the page keeps the "
        "sound. `catching_up`: kept sound is still arriving, so the agent stays quiet."
    )
    level: float = Field(ge=0, le=1, description="How loud it is now, from silence to as loud as it gets.")
    behind: int = Field(ge=0, description="How many milliseconds of sound are still to come.")
    microphone: PageId | None = Field(
        description="The page that has the microphone. Null if there's none, or if it's a Meet call."
    )


class ServiceHealth(Pattern):
    """One thing the program needs from outside itself, such as the hearing service."""

    name: Text = Field(description="A short name that stays the same, such as `hearing`.")
    label: Text = Field(description="The name to show, such as `Hearing`.")
    state: Literal["ok", "slow", "down", "off"]
    note: str = Field(description="What's wrong and how to fix it, in plain words. Empty when all is well.")


class Money(Pattern):
    """Claude money for one use. Each use has its own key and its own limit, in US dollars."""

    use: Literal["building", "live", "pull_requests"]
    limit_usd: float = Field(ge=0)
    spent_usd: float = Field(ge=0)
    left_usd: float = Field(ge=0)
    state: Literal["ok", "half_used", "nearly_used", "used_up"] = Field(
        description="Decided by the program, so pages needn't know the limits. From `half_used` on, people "
        "are told. `used_up`: no more calls are made."
    )


class ServerHealth(Pattern):
    """How busy the server is."""

    load: float = Field(
        ge=0, description="Jobs running or waiting, for each processor thread. Above 1, some are waiting."
    )
    free_memory_mb: int = Field(ge=0)
    too_busy: bool = Field(description="True when it's too busy to hold a meeting.")


type ScreenId = Annotated[
    str,
    Field(
        pattern=r"^screen-[a-z0-9]+(-[a-z0-9]+)*$",
        max_length=80,
        description="Names one picture of a shared screen: `screen-`, then small letters, digits and single hyphens.",
    ),
]


class Screen(Pattern):
    """A picture of the screen somebody shared in a Google Meet call, saved because cards came of what was said then.

    A page shows it from `/api/screens/<id>`. Nothing but the shared screen is in it.
    """

    id: ScreenId
    at: Ms = Field(description="When it was on the screen first.")
    width: int = Field(gt=0, description="In pixels.")
    height: int = Field(gt=0, description="In pixels.")
    cards: tuple[CardId, ...] = Field(
        description="The cards it belongs to, oldest first. Empty once it's deleted, with the meeting's voices."
    )


# From the program to a page


class ToPageEvent(Pattern):
    at: Ms | None = Field(description="When it happened in the meeting, or null outside a meeting.")


class Hello(ToPageEvent):
    """The first message on every connection."""

    type: Literal["hello"] = "hello"
    page: PageId = Field(description="This page's own ID.")
    features: tuple[Feature, ...] = Field(description="What's switched on. A page shows no button for anything else.")


class Snapshot(ToPageEvent):
    """Everything there is to show now."""

    type: Literal["snapshot"] = "snapshot"
    meeting: Meeting | None = Field(description="The meeting that's on or the last one shown, or null if none.")
    board: Board
    speakers: tuple[Speaker, ...]
    lines: tuple[Line, ...]
    gaps: tuple[Gap, ...]
    suggestions: tuple[Suggestion, ...] = Field(description="The open ones.")
    final_questions: tuple[FinalQuestion, ...] = Field(description="The open ones.")
    conflict_questions: tuple[ConflictQuestion, ...] = Field(default=(), description="The open ones.")
    hand: Hand | None = Field(description="The raised hand, or null if it's down.")
    answers: tuple[Answer, ...] = Field(description="All of this meeting's, oldest first.")
    agent: AgentState
    health: "Health"


class StepMade(ToPageEvent):
    """A step was made. A page shows what came out and needs no rules of its own."""

    type: Literal["step"] = "step"
    step: Step
    cards: tuple[Card, ...] = Field(description="Every card it added or changed, as it is after the step.")
    links: tuple[CardLink, ...] = Field(description="Every link it added or changed, as it is after the step.")


class SuggestionMade(ToPageEvent):
    """A new suggestion, or an earlier one that was taken or dismissed."""

    type: Literal["suggestion"] = "suggestion"
    suggestion: Suggestion


class Heard(ToPageEvent):
    """Live text. The same line comes again as more of it is heard, and once more when it's settled."""

    type: Literal["heard"] = "heard"
    line: Line


class Speakers(ToPageEvent):
    """A new voice, or a voice that got a name."""

    type: Literal["speakers"] = "speakers"
    speakers: tuple[Speaker, ...] = Field(description="All of them, not only the new one.")


class SoundLost(ToPageEvent):
    """Some of the meeting's sound will never arrive."""

    type: Literal["gap"] = "gap"
    gap: Gap


class AgentChanged(ToPageEvent):
    """What the agent is doing now. Its hand is separate: see `hand_up`."""

    type: Literal["agent"] = "agent"
    state: AgentState


class FinalQuestionAsked(ToPageEvent):
    """The board asks "final, or just an idea?"."""

    type: Literal["final_question"] = "final_question"
    question: FinalQuestion


class FinalQuestionAnswered(ToPageEvent):
    """A final question is closed. Its effect on the card comes as a `step`."""

    type: Literal["final_answer"] = "final_answer"
    question: QuestionId
    answer: FinalChoice | None = Field(
        description="Null if it closed without an answer, such as when the card was withdrawn."
    )


class ConflictQuestionAsked(ToPageEvent):
    """The board asks "replace, keep both, or cancel?".

    The same question comes again when one of the older decisions no longer counts, and when its answer was undone.
    """

    type: Literal["conflict_question"] = "conflict_question"
    question: ConflictQuestion


class ConflictQuestionAnswered(ToPageEvent):
    """A conflict question is closed. What the answer does to the cards and links comes as `step`s."""

    type: Literal["conflict_answer"] = "conflict_answer"
    question: QuestionId
    answer: ConflictChoice | None = Field(
        description="Null if it closed without an answer, such as when the new card was withdrawn."
    )


class HandUp(ToPageEvent):
    """The agent raised its hand."""

    type: Literal["hand_up"] = "hand_up"
    hand: Hand


class HandDown(ToPageEvent):
    """The agent's hand went down."""

    type: Literal["hand_down"] = "hand_down"
    hand: HandId
    because: Literal["called_on", "dismissed", "ignored", "settled"] = Field(
        description="`ignored`: nobody reacted in time. `settled`: the team sorted it out by itself."
    )


class AnswerGiven(ToPageEvent):
    """A new answer, or how far an earlier one has been spoken."""

    type: Literal["answer"] = "answer"
    answer: Answer


class Health(ToPageEvent):
    """How everything is doing. Sent every second or so, and at once when something breaks."""

    type: Literal["health"] = "health"
    sound: SoundHealth
    services: tuple[ServiceHealth, ...]
    money: tuple[Money, ...]
    server: ServerHealth


class ScreenShown(ToPageEvent):
    """A card got a picture of the shared screen. The same picture comes again when another card gets it too, and
    once more with no cards when it's deleted."""

    type: Literal["screen"] = "screen"
    screen: Screen


class Refused(ToPageEvent):
    """What this page asked for didn't happen. Only the page that asked gets it."""

    type: Literal["refused"] = "refused"
    request: RequestId
    because: RefusedBecause
    message: Text = Field(description="The same in plain words, to show to a person.")


type ToPage = Annotated[
    Hello
    | Snapshot
    | StepMade
    | SuggestionMade
    | Heard
    | Speakers
    | SoundLost
    | AgentChanged
    | FinalQuestionAsked
    | FinalQuestionAnswered
    | ConflictQuestionAsked
    | ConflictQuestionAnswered
    | HandUp
    | HandDown
    | AnswerGiven
    | Health
    | ScreenShown
    | Refused,
    Field(discriminator="type"),
]


# From a page to the program


class FromPageEvent(Pattern):
    request: RequestId


class StartMeeting(FromPageEvent):
    """Start a meeting. Only one can be on at a time."""

    type: Literal["start_meeting"] = "start_meeting"
    mode: MeetingMode
    title: Text
    people: tuple[Text, ...] = ()
    words: tuple[Text, ...] = Field(default=(), description="Special words to expect.")
    recording: str | None = Field(
        default=None,
        description="Which saved recording to play, by its name in the list the program gives. Never a path. "
        "Set exactly when `mode` is `recording`.",
    )
    everyone_agreed: bool = Field(default=False, description="Somebody tapped that everyone agreed to be recorded.")

    @model_validator(mode="after")
    def _is_ready(self) -> Self:
        if (self.mode == "recording") != (self.recording is not None):
            raise ValueError("`recording` is set exactly when `mode` is `recording`")
        if self.mode != "recording" and not self.everyone_agreed:
            raise ValueError("a live meeting starts only after everyone agreed to be recorded")
        return self


class EndMeeting(FromPageEvent):
    """End the meeting that's on."""

    type: Literal["end_meeting"] = "end_meeting"


class PauseListening(FromPageEvent):
    """Stop or go on listening, without ending the meeting. The meeting's clock goes on."""

    type: Literal["pause"] = "pause"
    on: bool = Field(description="True pauses, false goes on.")


class StepRequest(FromPageEvent):
    """Ask for one step or several. Either all of them are made, or none is and the page gets `refused`.

    The program gives the steps their numbers, time and author: a page's steps are always a person's.
    """

    type: Literal["step_request"] = "step_request"
    by: str | None = Field(default=None, description="Who is asking, or null if the page doesn't know.")
    actions: tuple[StepAction, ...] = Field(min_length=1)


class UndoRequest(FromPageEvent):
    """Ask to reverse one step."""

    type: Literal["undo"] = "undo"
    by: str | None = Field(default=None, description="Who is asking, or null if the page doesn't know.")
    step: int = Field(ge=1, description="The step's number.")


class AnswerSuggestion(FromPageEvent):
    """Take a suggestion or let it go. Taking it makes its step, with the person as its author."""

    type: Literal["answer_suggestion"] = "answer_suggestion"
    by: str | None = Field(default=None, description="Who is asking, or null if the page doesn't know.")
    suggestion: SuggestionId
    take: bool


class NameSpeaker(FromPageEvent):
    """Say who a voice is. Names every line of that voice, or one line when voices can't be told apart."""

    type: Literal["name_speaker"] = "name_speaker"
    speaker: SpeakerId | None = None
    line: LineId | None = None
    name: Text

    @model_validator(mode="after")
    def _names_one_thing(self) -> Self:
        if (self.speaker is None) == (self.line is None):
            raise ValueError("name a speaker or a line, and never both")
        return self


class Mute(FromPageEvent):
    """Turn the agent's voice off or on. It goes on listening, and answers in writing."""

    type: Literal["mute"] = "mute"
    on: bool = Field(description="True mutes, false lets it speak again.")


class Ask(FromPageEvent):
    """Ask the agent something without saying its name."""

    type: Literal["ask"] = "ask"
    text: Text | None = Field(
        description="The typed question, or null to take the next thing said aloud as the question."
    )


class StopSpeaking(FromPageEvent):
    """Stop the answer that's being spoken now. Saying so aloud does the same."""

    type: Literal["stop_speaking"] = "stop_speaking"


class AnswerFinal(FromPageEvent):
    """Answer "final, or just an idea?"."""

    type: Literal["answer_final"] = "answer_final"
    by: str | None = Field(default=None, description="Who is answering, or null if the page doesn't know.")
    question: QuestionId
    answer: FinalChoice


class AnswerConflict(FromPageEvent):
    """Answer "replace, keep both, or cancel?". Undoing any step of the answer undoes the whole answer."""

    type: Literal["answer_conflict"] = "answer_conflict"
    by: str | None = Field(default=None, description="Who is answering, or null if the page doesn't know.")
    question: QuestionId
    answer: ConflictChoice


class CallOnHand(FromPageEvent):
    """Let the agent say what its hand is up for."""

    type: Literal["call_on_hand"] = "call_on_hand"
    hand: HandId


class DismissHand(FromPageEvent):
    """Not now."""

    type: Literal["dismiss_hand"] = "dismiss_hand"
    hand: HandId


type FromPage = Annotated[
    StartMeeting
    | EndMeeting
    | PauseListening
    | StepRequest
    | UndoRequest
    | AnswerSuggestion
    | NameSpeaker
    | Mute
    | Ask
    | StopSpeaking
    | AnswerFinal
    | AnswerConflict
    | CallOnHand
    | DismissHand,
    Field(discriminator="type"),
]

Snapshot.model_rebuild()
