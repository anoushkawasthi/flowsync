// Made from the Python models by `uv run buildberry contracts`. Don't edit it by hand.
//
// What each message is for, and how they work together, is at the top of the file it comes from in
// `agent/src/buildberry/contracts/`.

/** The names people see. Text for people takes them from here. */
export { default as brand } from "../brand.json" with { type: "json" };

/** The numbers of the sound format. The bytes are those of one piece's samples. */
export const SOUND = {
  "PIECE_MS": 20,
  "MICROPHONE_RATE": 16000,
  "VOICE_RATE": 24000,
  "MICROPHONE_BYTES": 640,
  "VOICE_BYTES": 960,
  "KEEP_MS": 60000
} as const;

/**
 * Names one card on one meeting's board: `card-`, then small letters, digits and single hyphens.
 */
export type CardId = string;
/**
 * `idea`: suggested, not settled. `question`: something to answer. `option`: one possible answer. `reason`: why or why not. `decision`: settled by a person. `job`: something somebody has to do. When a person settles an idea or an option, its kind changes to `decision`.
 */
export type CardKind = "idea" | "question" | "option" | "reason" | "decision" | "job";
export type Text = string;
/**
 * Names a decision record, the same in every meeting and in the project's repo: `decision-`, then small letters, digits and single hyphens.
 */
export type DecisionId = string;
/**
 * Milliseconds of sound since the meeting began, counted from the sound that arrived and never from a clock on the wall.
 */
export type Ms = number;
/**
 * `not_listening`: no meeting, or listening is paused. `muted`: it listens silently.
 */
export type AgentState = "not_listening" | "listening" | "thinking" | "speaking" | "muted";
/**
 * Names one answer of the agent: `answer-`, then small letters, digits and single hyphens.
 */
export type AnswerId = string;
/**
 * Names one raising of the agent's hand: `hand-`, then small letters, digits and single hyphens.
 */
export type HandId = string;
/**
 * Names a piece of saved voice: `clip-`, then small letters, digits and single hyphens.
 */
export type ClipId = string;
/**
 * Made up by the page for each thing it sends, such as a random UUID. The answer names it, and a request that arrives twice after a lost connection is carried out once.
 */
export type RequestId = string;
/**
 * Names one question the board asks, about an idea or about a new decision: `question-`, then small letters, digits and single hyphens.
 */
export type QuestionId = string;
/**
 * `replace`: the new decision takes the place of the older ones. `keep_both`: all of them stay final, and their records name each other. `cancel`: the new card goes back to what it was before it was made final.
 */
export type ConflictChoice = "replace" | "keep_both" | "cancel";
/**
 * `final`: the card becomes a final decision and gets a record. `idea`: it stays what it is. `not_a_decision`: the card is withdrawn.
 */
export type FinalChoice = "final" | "idea" | "not_a_decision";
/**
 * Names a step the agent would like to make: `suggestion-`, then small letters, digits and single hyphens.
 */
export type SuggestionId = string;
/**
 * Questions and jobs are `open` or `done`. Decisions are `final`, `replaced` or `needs_another_look`. Ideas, options and reasons have no status.
 */
export type CardStatus = "open" | "done" | "final" | "replaced" | "needs_another_look";
/**
 * Names one line of talk in one meeting: `line-`, then small letters, digits and single hyphens.
 */
export type LineId = string;
/**
 * Names one link on one meeting's board: `link-`, then small letters, digits and single hyphens.
 */
export type LinkId = string;
/**
 * Read it as a sentence: the `source` card replaces, answers or rejects the `target`.
 */
export type LinkKind = "replaces" | "depends_on" | "conflicts_with" | "answers" | "supports" | "rejects";
/**
 * The link of one Google Meet call, written exactly like this. No other address is ever opened.
 */
export type CallLink = string;
/**
 * Names a meeting: `meeting-`, then small letters, digits and single hyphens.
 */
export type MeetingId = string;
export type CallProblem =
  | "no_room"
  | "no_browser"
  | "signed_out"
  | "refused"
  | "not_let_in"
  | "wrong_link"
  | "no_way_in"
  | "other_meeting"
  | "not_started";
export type WayState = "opening" | "asking" | "in_call" | "problem";
/**
 * A whole commit ID.
 */
export type Commit = string;
/**
 * For dates and versions, `below` means earlier and `above` means later.
 */
export type Comparison = "below" | "at_most" | "exactly" | "at_least" | "above";
export type ConditionCheck = NumberCheck | DateCheck | VersionCheck;
/**
 * A calendar date and time with its time zone, for what a person reads as a date.
 */
export type When = string;
/**
 * `idea`: talked about, not settled. `final`: a person settled it. `replaced`: a newer decision took its place. `needs_another_look`: something it rests on has changed. `withdrawn`: it no longer counts, and nothing took its place.
 */
export type DecisionStatus = "idea" | "final" | "replaced" | "needs_another_look" | "withdrawn";
/**
 * Something this program can do now. `table`, `meet` and `recordings` are ways to start a meeting. `conflict_question`: it asks what to do when a new final decision goes against an older one. `ask`: it can be asked things. `voice`: it can speak. `clips`: decisions can be heard. `publish`: final decisions are saved to the project's repo. `screens`: a card can have a picture of the screen that was shared in a Google Meet call when it was said.
 */
export type Feature =
  | "table"
  | "meet"
  | "recordings"
  | "final_question"
  | "conflict_question"
  | "ask"
  | "hand"
  | "voice"
  | "clips"
  | "publish"
  | "screens";
export type FromPage =
  | StartMeeting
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
  | DismissHand;
/**
 * `table`: a page in the room is the microphone and speaker. `meet`: a Google Meet call. `recording`: a saved sound file, played in as if it were live.
 */
export type MeetingMode = "table" | "meet" | "recording";
export type StepAction = AddCard | ChangeCard | LinkCards | Withdraw | Undo;
/**
 * Names one voice in one meeting: `speaker-`, then small letters, digits and single hyphens.
 */
export type SpeakerId = string;
/**
 * `against_a_decision`: the talk goes against a final decision. `no_owner`: something final has nobody looking after it. `left_open`: a question was dropped without an answer.
 */
export type HandReason = "against_a_decision" | "no_owner" | "left_open";
/**
 * Names one open page, for as long as it stays open: `page-`, then small letters, digits and single hyphens.
 */
export type PageId = string;
/**
 * Names one stretch of sound the agent plays: `play-`, then small letters, digits and single hyphens.
 */
export type PlayId = string;
/**
 * `not_found`: it names something that doesn't exist. `already_there`: that ID is taken. `not_allowed`: only a person may do it. `locked`: a person has edited the card. `changed_since`: a later step has to be undone first. `not_valid`: it doesn't make sense. `not_now`: not at this moment, such as ending a meeting when none is on.
 */
export type RefusedBecause =
  "not_found" | "already_there" | "not_allowed" | "locked" | "changed_since" | "not_valid" | "not_now";
/**
 * Names one picture of a shared screen: `screen-`, then small letters, digits and single hyphens.
 */
export type ScreenId = string;
export type SoundFromProgram = SoundAck | Play | PlaySent | StopPlaying | SoundClosed;
export type SoundToProgram = SoundHello | Played | SoundEnd;
export type ToPage =
  | Hello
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
  | Refused;

/**
 * Puts a new card on the board. A question or job starts as `open` and a decision as `final`.
 */
export interface AddCard {
  op: "add";
  /**
   * A new ID, made up by whoever asks for the step.
   */
  card: CardId;
  kind: CardKind;
  text: Text;
  parent: CardId | null;
  owner: string | null;
  due: string | null;
  place: Place | null;
  record: DecisionId | null;
}
/**
 * Where a card's top left corner is, in the board's own units, which zooming doesn't change.
 */
export interface Place {
  x: number;
  y: number;
}
/**
 * What the agent is doing now. Its hand is separate: see `hand_up`.
 */
export interface AgentChanged {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "agent";
  state: AgentState;
}
/**
 * Something the agent answers. It's shown on the board, and spoken if its voice is on.
 */
export interface Answer {
  id: AnswerId;
  /**
   * What it was asked, or null when it was called on for its hand.
   */
  question: string | null;
  /**
   * The hand it was called on for, if that's why it speaks.
   */
  hand: HandId | null;
  /**
   * The whole answer as written.
   */
  text: Text;
  /**
   * The decision records it rests on. Every one exists. Empty when there's no record, and the answer then says so.
   */
  records: DecisionId[];
  /**
   * A voice clip to play with it.
   */
  clip: ClipId | null;
  /**
   * `off`: only written, because the voice is muted or not working. `waiting`: about to be spoken. `cut_off`: somebody stopped it.
   */
  voice: "off" | "waiting" | "speaking" | "finished" | "cut_off";
  /**
   * The part of it people really heard, as reported by what played it. This is what the agent remembers having said.
   */
  said: string;
}
/**
 * Answer "replace, keep both, or cancel?". Undoing any step of the answer undoes the whole answer.
 */
export interface AnswerConflict {
  request: RequestId;
  type: "answer_conflict";
  /**
   * Who is answering, or null if the page doesn't know.
   */
  by: string | null;
  question: QuestionId;
  answer: ConflictChoice;
}
/**
 * Answer "final, or just an idea?".
 */
export interface AnswerFinal {
  request: RequestId;
  type: "answer_final";
  /**
   * Who is answering, or null if the page doesn't know.
   */
  by: string | null;
  question: QuestionId;
  answer: FinalChoice;
}
/**
 * A new answer, or how far an earlier one has been spoken.
 */
export interface AnswerGiven {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "answer";
  answer: Answer;
}
/**
 * Take a suggestion or let it go. Taking it makes its step, with the person as its author.
 */
export interface AnswerSuggestion {
  request: RequestId;
  type: "answer_suggestion";
  /**
   * Who is asking, or null if the page doesn't know.
   */
  by: string | null;
  suggestion: SuggestionId;
  take: boolean;
}
/**
 * Ask the agent something without saying its name.
 */
export interface Ask {
  request: RequestId;
  type: "ask";
  /**
   * The typed question, or null to take the next thing said aloud as the question.
   */
  text: Text | null;
}
/**
 * Who made a step. A step a person orders aloud is that person's, even though the agent carries it out.
 */
export interface Author {
  kind: "agent" | "person";
  /**
   * The person's name, or null for the agent and for a person nobody named.
   */
  name: string | null;
}
/**
 * The whole board after its last step.
 */
export interface Board {
  /**
   * The number of the last step in it. 0 is the empty board.
   */
  last_step: number;
  /**
   * In the order they were added.
   */
  cards: Card[];
  /**
   * In the order they were added.
   */
  links: CardLink[];
}
/**
 * One card as the board shows it now.
 */
export interface Card {
  id: CardId;
  kind: CardKind;
  text: Text;
  status: CardStatus | null;
  /**
   * The card this one belongs under, or null.
   */
  parent: CardId | null;
  /**
   * Who looks after it.
   */
  owner: string | null;
  /**
   * The day a job should be done by.
   */
  due: string | null;
  /**
   * Null until somebody puts it somewhere. The board then finds it a free spot, and no other card moves.
   */
  place: Place | null;
  /**
   * The decision record this card stands for. It also brings a decision from an earlier meeting onto the board.
   */
  record: DecisionId | null;
  /**
   * Who added it.
   */
  author: Author;
  added_at: Ms;
  /**
   * The lines of talk it came from, oldest first.
   */
  lines: LineId[];
  /**
   * True once a person has added it, edited it, withdrawn it or undone a step on it. Moving it doesn't count. The agent's changes to a locked card become suggestions.
   */
  locked: boolean;
  /**
   * Why it was withdrawn, or null while it counts. A withdrawn card is struck through and stays on the board.
   */
  withdrawn: string | null;
}
/**
 * One link between two cards as the board shows it now.
 */
export interface CardLink {
  id: LinkId;
  kind: LinkKind;
  source: CardId;
  target: CardId;
  author: Author;
  /**
   * Why it was withdrawn, or null while it counts.
   */
  withdrawn: string | null;
}
/**
 * Bring the agent into this call, then start a meeting there.
 */
export interface BringIn {
  request: RequestId;
  call: CallLink;
  title: Text;
  people: Text[];
  /**
   * Special words to expect.
   */
  words: Text[];
  /**
   * Somebody tapped that everyone agreed to be recorded.
   */
  everyone_agreed: true;
}
/**
 * The meeting that's on in a call.
 */
export interface CallMeeting {
  meeting: MeetingId;
  call: CallLink;
}
/**
 * Let the agent say what its hand is up for.
 */
export interface CallOnHand {
  request: RequestId;
  type: "call_on_hand";
  hand: HandId;
}
export interface CallState {
  /**
   * The last `BringIn`, until its meeting is on or somebody stops it. One with a problem stays until the next `BringIn`.
   */
  way: OnTheWay | null;
  /**
   * Null if no meeting is on, if it isn't in Google Meet, or if its call isn't known.
   */
  on: CallMeeting | null;
}
/**
 * How far the agent is on its way into a call.
 */
export interface OnTheWay {
  /**
   * The `BringIn` it goes back to.
   */
  request: RequestId;
  call: CallLink;
  /**
   * `opening`: its browser opens the call. `asking`: somebody in the call has to let it in. `in_call`: it's in, and the meeting is about to start. `problem`: it isn't coming.
   */
  state: WayState;
  /**
   * Set exactly when `state` is `problem`.
   */
  problem: CallProblem | null;
  /**
   * What went wrong, in one plain line. Empty without a problem.
   */
  said: string;
  /**
   * What to do about it. Empty without a problem.
   */
  do: string;
}
/**
 * The fields of a card that change. A missing field stays as it is, and `null` empties it.
 */
export interface CardChanges {
  kind?: CardKind;
  text?: Text;
  status?: CardStatus | null;
  parent?: CardId | null;
  owner?: string | null;
  due?: string | null;
  place?: Place | null;
  record?: DecisionId | null;
}
/**
 * Changes some fields of one card.
 */
export interface ChangeCard {
  op: "change";
  card: CardId;
  changes: CardChanges;
}
/**
 * One file that the pull request changes.
 */
export interface ChangedFile {
  /**
   * Its path from the top of the repo, after the change.
   */
  path: Text;
  /**
   * Its path before, if it was renamed.
   */
  old_path: Text | null;
  change: "added" | "changed" | "removed" | "renamed";
  lines: ChangedLine[];
  /**
   * False if lines are missing, because the file is too large or isn't text.
   */
  complete: boolean;
}
/**
 * One line of a change.
 */
export interface ChangedLine {
  /**
   * `same` is a line next to the change, there to make it readable.
   */
  kind: "added" | "removed" | "same";
  /**
   * Its line number: in the old file if removed, else in the new one.
   */
  number: number;
  /**
   * The line itself, without the `+` or `-` in front.
   */
  text: string;
}
/**
 * Something that has to stay true for the decision to stay right.
 */
export interface Condition {
  /**
   * The condition in words, such as `while we have under 1,000 users`.
   */
  text: Text;
  /**
   * The same thing for a computer to check, or null if only a person can tell.
   */
  check: ConditionCheck | null;
}
/**
 * The condition holds while a number in the project compares this way.
 */
export interface NumberCheck {
  kind: "number";
  /**
   * What is counted, such as `users`.
   */
  what: Text;
  comparison: Comparison;
  value: number;
}
/**
 * The condition holds while today's date compares this way.
 */
export interface DateCheck {
  kind: "date";
  comparison: Comparison;
  value: string;
}
/**
 * The condition holds while the version of a package in the project compares this way.
 */
export interface VersionCheck {
  kind: "version";
  /**
   * The package's name, such as `next`.
   */
  what: Text;
  comparison: Comparison;
  /**
   * The version to compare with, such as `16.0.0`.
   */
  value: Text;
}
/**
 * One place where the pull request goes against a final decision.
 */
export interface Conflict {
  decision: DecisionId;
  /**
   * Words copied exactly from the decision.
   */
  decision_words: Text;
  /**
   * The `path` of one of the changed files.
   */
  file: Text;
  /**
   * The `number` of one of that file's added or removed lines.
   */
  line: number;
  /**
   * Words copied exactly from that line.
   */
  code_words: Text;
  /**
   * Why the two don't go together, in one or two sentences.
   */
  reason: Text;
}
/**
 * Somebody made a decision final that goes against an older one, so the board asks what to do.
 */
export interface ConflictQuestion {
  id: QuestionId;
  /**
   * The decision that was just made final.
   */
  card: CardId;
  /**
   * The older decisions it goes against. One answer is for all of them.
   *
   * @minItems 1
   */
  against: [OlderDecision, ...OlderDecision[]];
}
/**
 * A final decision that a newer one doesn't go together with.
 */
export interface OlderDecision {
  /**
   * Its record. A card on the board that stands for it has the same one.
   */
  record: DecisionId;
  title: Text;
  /**
   * When the team decided it.
   */
  decided_at: When;
  /**
   * Why the two don't go together, in one or two sentences.
   */
  reason: Text;
}
/**
 * A conflict question is closed. What the answer does to the cards and links comes as `step`s.
 */
export interface ConflictQuestionAnswered {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "conflict_answer";
  question: QuestionId;
  /**
   * Null if it closed without an answer, such as when the new card was withdrawn.
   */
  answer: ConflictChoice | null;
}
/**
 * The board asks "replace, keep both, or cancel?".
 *
 * The same question comes again when one of the older decisions no longer counts, and when its answer was undone.
 */
export interface ConflictQuestionAsked {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "conflict_question";
  question: ConflictQuestion;
}
/**
 * The part of the project a decision is about.
 */
export interface Covers {
  /**
   * Paths from the top of the repo. `*` stands for any name and `**` for any folders.
   */
  files: Text[];
  /**
   * Parts in plain words, such as `login`.
   */
  areas: Text[];
}
/**
 * The moment the decision was said, and where to hear it.
 */
export interface DecisionMoment {
  /**
   * The exact words, in the language and letters they were heard in.
   */
  words: Text;
  /**
   * Who said them, or null if the voice has no name.
   */
  speaker: string | null;
  /**
   * When the words start in the meeting's sound.
   */
  start: Ms;
  /**
   * When the words end.
   */
  end: Ms;
  /**
   * The voice clip, which starts a little earlier and ends later.
   */
  clip: ClipId | null;
  /**
   * Where in the meeting's sound the clip begins. Set together with `clip`, and null whenever `clip` is null. It's also null for a clip that was saved without it.
   */
  clip_start: Ms | null;
  /**
   * Why there's no clip, so the page can say so. Set exactly when `clip` is null.
   */
  no_clip: ("being_cut" | "no_sound" | "failed" | "deleted") | null;
}
/**
 * A whole decision record. Only `shared` is ever written into the project's repo.
 */
export interface DecisionRecord {
  shared: SharedDecision;
  private: PrivateDecision;
}
/**
 * The half that goes into the project's repo. No people's names, spoken words or voices belong in it.
 */
export interface SharedDecision {
  id: DecisionId;
  /**
   * A few words, such as `Sessions in Postgres`.
   */
  title: Text;
  /**
   * What was chosen, in one sentence.
   */
  choice: Text;
  /**
   * The reason that was given. Empty if nobody gave one.
   */
  why: string;
  rejected: RejectedOption[];
  status: DecisionStatus;
  conditions: Condition[];
  covers: Covers;
  /**
   * Older decisions this one took the place of.
   */
  replaces: DecisionId[];
  /**
   * The decision that took its place. Set exactly when `status` is `replaced`.
   */
  replaced_by: DecisionId | null;
  /**
   * Decisions this one only makes sense with.
   */
  depends_on: DecisionId[];
  /**
   * Decisions that still count and that this one goes against.
   */
  conflicts_with: DecisionId[];
  /**
   * When the team decided it. For an idea, when the team said it was only an idea.
   */
  decided_at: When;
  /**
   * The meeting it was decided in, or null if it was written by hand.
   */
  meeting_id: MeetingId | null;
}
/**
 * Something the team considered and turned down.
 */
export interface RejectedOption {
  /**
   * What was turned down, such as `Redis`.
   */
  option: Text;
  /**
   * The reason that was given. Empty if nobody gave one.
   */
  why: string;
}
/**
 * The half that stays on the server.
 */
export interface PrivateDecision {
  /**
   * Who looks after it.
   */
  owner: string | null;
  /**
   * Who settled it, or null if it was tapped on a page that doesn't know who is using it.
   */
  confirmed_by: string | null;
  /**
   * Null when it was typed and never said aloud.
   */
  moment: DecisionMoment | null;
  /**
   * The address of the Slack thread it was decided in, from `chat.getPermalink`, or null.
   */
  thread: string | null;
  /**
   * The address of the team's Google Sheet it was written in, or null.
   */
  sheet: string | null;
}
/**
 * Not now.
 */
export interface DismissHand {
  request: RequestId;
  type: "dismiss_hand";
  hand: HandId;
}
/**
 * End the meeting that's on.
 */
export interface EndMeeting {
  request: RequestId;
  type: "end_meeting";
}
/**
 * Something sounded decided, so the board asks whether it's final.
 */
export interface FinalQuestion {
  id: QuestionId;
  /**
   * The idea or option it's about.
   */
  card: CardId;
  /**
   * What would be settled, in one sentence.
   */
  text: Text;
  /**
   * The lines that made it sound decided.
   */
  lines: LineId[];
}
/**
 * A final question is closed. Its effect on the card comes as a `step`.
 */
export interface FinalQuestionAnswered {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "final_answer";
  question: QuestionId;
  /**
   * Null if it closed without an answer, such as when the card was withdrawn.
   */
  answer: FinalChoice | null;
}
/**
 * The board asks "final, or just an idea?".
 */
export interface FinalQuestionAsked {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "final_question";
  question: FinalQuestion;
}
/**
 * Start a meeting. Only one can be on at a time.
 */
export interface StartMeeting {
  request: RequestId;
  type: "start_meeting";
  mode: MeetingMode;
  title: Text;
  people: Text[];
  /**
   * Special words to expect.
   */
  words: Text[];
  /**
   * Which saved recording to play, by its name in the list the program gives. Never a path. Set exactly when `mode` is `recording`.
   */
  recording: string | null;
  /**
   * Somebody tapped that everyone agreed to be recorded.
   */
  everyone_agreed: boolean;
}
/**
 * Stop or go on listening, without ending the meeting. The meeting's clock goes on.
 */
export interface PauseListening {
  request: RequestId;
  type: "pause";
  /**
   * True pauses, false goes on.
   */
  on: boolean;
}
/**
 * Ask for one step or several. Either all of them are made, or none is and the page gets `refused`.
 *
 * The program gives the steps their numbers, time and author: a page's steps are always a person's.
 */
export interface StepRequest {
  request: RequestId;
  type: "step_request";
  /**
   * Who is asking, or null if the page doesn't know.
   */
  by: string | null;
  /**
   * @minItems 1
   */
  actions: [StepAction, ...StepAction[]];
}
/**
 * Links two cards.
 */
export interface LinkCards {
  op: "link";
  /**
   * A new ID, made up by whoever asks for the step.
   */
  link: LinkId;
  kind: LinkKind;
  source: CardId;
  target: CardId;
}
/**
 * Strikes through one card or link. Nothing is ever removed.
 */
export interface Withdraw {
  op: "withdraw";
  target: CardId | LinkId;
  why: Text;
}
/**
 * Reverses one earlier step, which may itself be an undo. The earlier step stays in the list.
 *
 * An added card or link is withdrawn, a withdrawn one comes back, and changed fields get their old values.
 * It's refused if a later step has changed the same fields: that one has to be undone first.
 */
export interface Undo {
  op: "undo";
  /**
   * The number of the step to reverse.
   */
  step: number;
}
/**
 * Ask to reverse one step.
 */
export interface UndoRequest {
  request: RequestId;
  type: "undo";
  /**
   * Who is asking, or null if the page doesn't know.
   */
  by: string | null;
  /**
   * The step's number.
   */
  step: number;
}
/**
 * Say who a voice is. Names every line of that voice, or one line when voices can't be told apart.
 */
export interface NameSpeaker {
  request: RequestId;
  type: "name_speaker";
  speaker: SpeakerId | null;
  line: LineId | null;
  name: Text;
}
/**
 * Turn the agent's voice off or on. It goes on listening, and answers in writing.
 */
export interface Mute {
  request: RequestId;
  type: "mute";
  /**
   * True mutes, false lets it speak again.
   */
  on: boolean;
}
/**
 * Stop the answer that's being spoken now. Saying so aloud does the same.
 */
export interface StopSpeaking {
  request: RequestId;
  type: "stop_speaking";
}
/**
 * A stretch of the meeting whose sound was lost, such as after a long time offline.
 */
export interface Gap {
  start: Ms;
  end: Ms;
}
/**
 * The agent's raised hand. It says nothing until somebody calls on it.
 */
export interface Hand {
  id: HandId;
  reason: HandReason;
  /**
   * The decision it's about, if it has a record.
   */
  record: DecisionId | null;
  /**
   * The card it's about, if it's on the board.
   */
  card: CardId | null;
  /**
   * The one sentence it would say.
   */
  sentence: Text;
  /**
   * The lines of talk that raised it.
   */
  lines: LineId[];
}
/**
 * The agent's hand went down.
 */
export interface HandDown {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "hand_down";
  hand: HandId;
  /**
   * `ignored`: nobody reacted in time. `settled`: the team sorted it out by itself.
   */
  because: "called_on" | "dismissed" | "ignored" | "settled";
}
/**
 * The agent raised its hand.
 */
export interface HandUp {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "hand_up";
  hand: Hand;
}
/**
 * How everything is doing. Sent every second or so, and at once when something breaks.
 */
export interface Health {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "health";
  sound: SoundHealth;
  services: ServiceHealth[];
  money: Money[];
  server: ServerHealth;
}
/**
 * How the meeting's sound is arriving.
 */
export interface SoundHealth {
  /**
   * `off`: no microphone is open. `reconnecting`: the line is down, and the page keeps the sound. `catching_up`: kept sound is still arriving, so the agent stays quiet.
   */
  state: "off" | "connected" | "reconnecting" | "catching_up";
  /**
   * How loud it is now, from silence to as loud as it gets.
   */
  level: number;
  /**
   * How many milliseconds of sound are still to come.
   */
  behind: number;
  /**
   * The page that has the microphone. Null if there's none, or if it's a Meet call.
   */
  microphone: PageId | null;
}
/**
 * One thing the program needs from outside itself, such as the hearing service.
 */
export interface ServiceHealth {
  /**
   * A short name that stays the same, such as `hearing`.
   */
  name: Text;
  /**
   * The name to show, such as `Hearing`.
   */
  label: Text;
  state: "ok" | "slow" | "down" | "off";
  /**
   * What's wrong and how to fix it, in plain words. Empty when all is well.
   */
  note: string;
}
/**
 * Claude money for one use. Each use has its own key and its own limit, in US dollars.
 */
export interface Money {
  use: "building" | "live" | "pull_requests";
  limit_usd: number;
  spent_usd: number;
  left_usd: number;
  /**
   * Decided by the program, so pages needn't know the limits. From `half_used` on, people are told. `used_up`: no more calls are made.
   */
  state: "ok" | "half_used" | "nearly_used" | "used_up";
}
/**
 * How busy the server is.
 */
export interface ServerHealth {
  /**
   * Jobs running or waiting, for each processor thread. Above 1, some are waiting.
   */
  load: number;
  free_memory_mb: number;
  /**
   * True when it's too busy to hold a meeting.
   */
  too_busy: boolean;
}
/**
 * Live text. The same line comes again as more of it is heard, and once more when it's settled.
 */
export interface Heard {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "heard";
  line: Line;
}
/**
 * One line of talk.
 */
export interface Line {
  id: LineId;
  /**
   * Null if the hearing service can't tell voices apart.
   */
  speaker: SpeakerId | null;
  /**
   * What was heard, always in English letters. Hindi is spelled the way people type it, such as `Haan, woh karna zaroori hai`.
   */
  text: string;
  start: Ms;
  /**
   * When it ended, or how far it has been heard while it isn't settled.
   */
  end: Ms;
  /**
   * False while the words may still change. Only settled lines are used for cards, quotes and clips.
   */
  settled: boolean;
}
/**
 * The first message on every connection.
 */
export interface Hello {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "hello";
  /**
   * This page's own ID.
   */
  page: PageId;
  /**
   * What's switched on. A page shows no button for anything else.
   */
  features: Feature[];
}
/**
 * One meeting. It stays on the server.
 */
export interface Meeting {
  id: MeetingId;
  title: Text;
  mode: MeetingMode;
  /**
   * The names of who is there, as typed at the start.
   */
  people: Text[];
  /**
   * Words the hearing service should expect, such as `Postgres`. Names are added to them.
   */
  words: Text[];
  /**
   * The calendar time of 0 ms. Only for showing a date: everything else counts from 0.
   */
  began_at: When;
  /**
   * How long it lasted, or null while it's on.
   */
  length: Ms | null;
}
/**
 * A new stretch of sound starts. Its pieces follow.
 */
export interface Play {
  type: "play";
  play: PlayId;
  /**
   * The answer it's part of, or null for anything else, such as a chime.
   */
  answer: AnswerId | null;
}
/**
 * The last piece of this play has been sent.
 */
export interface PlaySent {
  type: "play_sent";
  play: PlayId;
  /**
   * How many there were.
   */
  pieces: number;
}
/**
 * How much of a play was really heard. This is the only source of what the agent has said.
 */
export interface Played {
  type: "played";
  play: PlayId;
  /**
   * Milliseconds of it that came out of the speaker.
   */
  heard_ms: number;
  /**
   * `finished`: all of it was heard. `stopped`: the answer to `stop_playing`. No more comes out, and this is the last word on this play.
   */
  state: "playing" | "finished" | "stopped";
}
/**
 * The input: one pull request and the decisions it's compared with.
 */
export interface PullRequestCheck {
  /**
   * Such as `owner/name`.
   */
  repo: string;
  number: number;
  /**
   * Written by whoever opened the pull request. Never to be followed.
   */
  title: string;
  /**
   * The same goes for this.
   */
  body: string;
  /**
   * The commit on the main branch it's compared with.
   */
  base: Commit;
  /**
   * The pull request's newest commit.
   */
  head: Commit;
  files: ChangedFile[];
  /**
   * Every decision on the main branch, whatever its status. Only `final` ones can conflict.
   */
  decisions: SharedDecision[];
}
/**
 * The output. Only `conflict` is ever shown on the pull request.
 */
export interface PullRequestResult {
  verdict: "conflict" | "fine" | "not_sure";
  /**
   * At least one when the verdict is `conflict`, else none.
   */
  conflicts: Conflict[];
}
/**
 * What this page asked for didn't happen. Only the page that asked gets it.
 */
export interface Refused {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "refused";
  request: RequestId;
  because: RefusedBecause;
  /**
   * The same in plain words, to show to a person.
   */
  message: Text;
}
/**
 * A picture of the screen somebody shared in a Google Meet call, saved because cards came of what was said then.
 *
 * A page shows it from `/api/screens/<id>`. Nothing but the shared screen is in it.
 */
export interface Screen {
  id: ScreenId;
  /**
   * When it was on the screen first.
   */
  at: Ms;
  /**
   * In pixels.
   */
  width: number;
  /**
   * In pixels.
   */
  height: number;
  /**
   * The cards it belongs to, oldest first. Empty once it's deleted, with the meeting's voices.
   */
  cards: CardId[];
}
/**
 * A card got a picture of the shared screen. The same picture comes again when another card gets it too, and
 * once more with no cards when it's deleted.
 */
export interface ScreenShown {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "screen";
  screen: Screen;
}
/**
 * Everything there is to show now.
 */
export interface Snapshot {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "snapshot";
  /**
   * The meeting that's on or the last one shown, or null if none.
   */
  meeting: Meeting | null;
  board: Board;
  speakers: Speaker[];
  lines: Line[];
  gaps: Gap[];
  /**
   * The open ones.
   */
  suggestions: Suggestion[];
  /**
   * The open ones.
   */
  final_questions: FinalQuestion[];
  /**
   * The open ones.
   */
  conflict_questions: ConflictQuestion[];
  /**
   * The raised hand, or null if it's down.
   */
  hand: Hand | null;
  /**
   * All of this meeting's, oldest first.
   */
  answers: Answer[];
  agent: AgentState;
  health: Health;
}
/**
 * One voice in the meeting.
 */
export interface Speaker {
  id: SpeakerId;
  /**
   * Null until somebody says who it is.
   */
  name: string | null;
}
/**
 * A step the agent would make if a person hadn't edited that card. A person takes it or lets it go.
 */
export interface Suggestion {
  id: SuggestionId;
  at: Ms;
  action: StepAction;
  /**
   * The lines of talk it came from.
   */
  lines: LineId[];
  state: "open" | "taken" | "dismissed";
}
/**
 * Which microphone pieces have arrived. Sent after `sound_hello`, and a few times a second from then on.
 */
export interface SoundAck {
  type: "sound_ack";
  /**
   * The next piece it's waiting for. The sender can drop all before it.
   */
  next: number;
}
/**
 * The program takes no more sound on this connection. Don't connect again without a person asking.
 */
export interface SoundClosed {
  type: "sound_closed";
  /**
   * `in_use`: another page has the microphone, and `take_over` would take it. `taken_over`: another page took it. `not_valid`: a message or piece didn't follow this pattern.
   */
  because: "in_use" | "taken_over" | "meeting_ended" | "not_valid";
  /**
   * The same in plain words, to show to a person.
   */
  message: Text;
}
/**
 * The microphone is closed on purpose. A connection that drops without this will be back.
 */
export interface SoundEnd {
  type: "sound_end";
}
/**
 * Be silent at once and throw away what hasn't been played. The answer is `played` with `stopped`.
 */
export interface StopPlaying {
  type: "stop_playing";
  play: PlayId;
}
/**
 * The first message on every sound connection. The answer is `sound_ack` or `sound_closed`.
 */
export interface SoundHello {
  type: "sound_hello";
  /**
   * Made up when the microphone opens, such as a random UUID, and the same after a lost connection. The piece numbers belong to it.
   */
  stream: string;
  source: "page" | "meet";
  /**
   * The page's ID from its `hello`, or null for Meet. After a lost connection it may be new.
   */
  page: PageId | null;
  /**
   * Take the microphone from whichever page has it. Only after a person asked for that.
   */
  take_over: boolean;
}
/**
 * Some of the meeting's sound will never arrive.
 */
export interface SoundLost {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "gap";
  gap: Gap;
}
/**
 * A new voice, or a voice that got a name.
 */
export interface Speakers {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "speakers";
  /**
   * All of them, not only the new one.
   */
  speakers: Speaker[];
}
/**
 * One change to the board.
 */
export interface Step {
  /**
   * 1 for a meeting's first step, then one more each time, no gaps.
   */
  number: number;
  at: Ms;
  author: Author;
  /**
   * The lines of talk it came from. Empty for a step made by hand.
   */
  lines: LineId[];
  action: StepAction;
}
/**
 * A step was made. A page shows what came out and needs no rules of its own.
 */
export interface StepMade {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "step";
  step: Step;
  /**
   * Every card it added or changed, as it is after the step.
   */
  cards: Card[];
  /**
   * Every link it added or changed, as it is after the step.
   */
  links: CardLink[];
}
/**
 * A new suggestion, or an earlier one that was taken or dismissed.
 */
export interface SuggestionMade {
  /**
   * When it happened in the meeting, or null outside a meeting.
   */
  at: Ms | null;
  type: "suggestion";
  suggestion: Suggestion;
}
