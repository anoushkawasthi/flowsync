// What a page knows about the meeting: one state, and one function that takes in each message from the program.

import type {
  AgentState,
  Answer,
  Card,
  CardId,
  CardLink,
  ConflictChoice,
  ConflictQuestion,
  Feature,
  FinalChoice,
  FinalQuestion,
  Gap,
  Hand,
  Health,
  Line,
  Meeting,
  MeetingId,
  Ms,
  PageId,
  Refused,
  Screen,
  Snapshot,
  Speaker,
  Suggestion,
  ToPage,
} from "@buildberry/contracts";

/** The last "final, or just an idea?" that was answered while this page was open. */
export interface Settled {
  card: CardId;
  choice: FinalChoice;
  at: Ms;
  /** The step it made, which can be undone. An idea that stays one makes none. */
  step: number | null;
}

/** The last "replace, keep both, or cancel?" that was answered while this page was open. */
export interface Clashed {
  question: ConflictQuestion;
  choice: ConflictChoice;
  at: Ms;
  /** A step of the answer. Undoing it undoes the whole answer and asks again. */
  step: number | null;
}

export interface Live {
  /** The connection to the program is open. */
  connected: boolean;
  /** The program has told what there is to show. */
  ready: boolean;
  page: PageId | null;
  features: Feature[];
  at: Ms | null;
  meeting: Meeting | null;
  cards: Card[];
  links: CardLink[];
  speakers: Speaker[];
  lines: Line[];
  gaps: Gap[];
  suggestions: Suggestion[];
  questions: FinalQuestion[];
  /** The open "replace, keep both, or cancel?" questions. */
  clashes: ConflictQuestion[];
  hand: Hand | null;
  answers: Answer[];
  agent: AgentState;
  health: Health | null;
  /** Its voice is off. It stays so while it's thinking. */
  muted: boolean;
  settled: Settled | null;
  clashed: Clashed | null;
  /** The newest step a person made while this page was open. An answer's steps come just before the answer. */
  lastStep: number | null;
  /** When the newest answer came or was last heard. Null if that was before this page opened. */
  answeredAt: Ms | null;
  /** The newest step a person made on each card while this page was open, and which card was last. */
  changes: Record<CardId, number>;
  lastChanged: CardId | null;
  refused: Refused | null;
  /** Pictures of a shared screen that came while this page was open, with the meeting that was on then. A picture
   * with no cards was deleted. */
  screens: ScreenCame[];
}

export interface ScreenCame {
  screen: Screen;
  meeting: MeetingId | null;
}

export const EMPTY: Live = {
  connected: false,
  ready: false,
  page: null,
  features: [],
  at: null,
  meeting: null,
  cards: [],
  links: [],
  speakers: [],
  lines: [],
  gaps: [],
  suggestions: [],
  questions: [],
  clashes: [],
  hand: null,
  answers: [],
  agent: "not_listening",
  health: null,
  muted: false,
  settled: null,
  clashed: null,
  lastStep: null,
  answeredAt: null,
  changes: {},
  lastChanged: null,
  refused: null,
  screens: [],
};

/** The same list with these put in: in place of the one with the same ID, or at the end. */
function put<T extends { id: string }>(list: T[], ...changed: T[]): T[] {
  const next = [...list];
  for (const one of changed) {
    const there = next.findIndex((old) => old.id === one.id);
    if (there < 0) next.push(one);
    else next[there] = one;
  }
  return next;
}

export const isOn = (live: Live) => live.meeting !== null && live.meeting.length === null;

function fromSnapshot(live: Live, shown: Snapshot): Live {
  const same = shown.meeting !== null && shown.meeting.id === live.meeting?.id;
  const { board, final_questions, conflict_questions, type: _, ...rest } = shown;
  return {
    ...live,
    ...rest,
    ready: true,
    cards: board.cards,
    links: board.links,
    questions: final_questions,
    clashes: conflict_questions,
    muted: shown.agent === "muted" || (same && live.muted && shown.agent !== "listening"),
    settled: same ? live.settled : null,
    clashed: same && !conflict_questions.some((one) => one.id === live.clashed?.question.id) ? live.clashed : null,
    lastStep: same ? live.lastStep : null,
    answeredAt: same ? live.answeredAt : null,
    changes: same ? live.changes : {},
    lastChanged: same ? live.lastChanged : null,
    screens: live.screens,
  };
}

/** One meeting as it was saved, for a page that only shows it. */
export const saved = (shown: Snapshot): Live => ({ ...fromSnapshot(EMPTY, shown), connected: true });

export function take(live: Live, message: ToPage): Live {
  const next = message.at !== null && message.at > (live.at ?? -1) ? { ...live, at: message.at } : live;
  const now = next.at ?? 0;
  switch (message.type) {
    case "hello":
      return { ...next, page: message.page, features: message.features };
    case "snapshot":
      return fromSnapshot(live, message);
    case "step": {
      const { step, cards, links } = message;
      const undone = step.action.op === "undo" ? step.action.step : null;
      const card = cards[0]?.id;
      const byPerson = step.author.kind === "person" && undone === null && card !== undefined;
      return {
        ...next,
        cards: put(next.cards, ...cards),
        links: put(next.links, ...links),
        settled: undone !== null && undone === next.settled?.step ? null : next.settled,
        clashed: undone !== null && undone === next.clashed?.step ? null : next.clashed,
        lastStep: step.author.kind === "person" ? step.number : next.lastStep,
        changes: byPerson ? { ...next.changes, [card]: step.number } : next.changes,
        lastChanged: byPerson ? card : undone !== null && card === next.lastChanged ? null : next.lastChanged,
      };
    }
    case "suggestion": {
      const open = put(next.suggestions, message.suggestion).filter((one) => one.state === "open");
      return { ...next, suggestions: open };
    }
    case "heard":
      return { ...next, lines: put(next.lines, message.line) };
    case "speakers":
      return { ...next, speakers: message.speakers };
    case "gap":
      return { ...next, gaps: [...next.gaps.filter((gap) => gap.start !== message.gap.start), message.gap] };
    case "agent": {
      const atRest = message.state === "listening" || message.state === "muted";
      return { ...next, agent: message.state, muted: atRest ? message.state === "muted" : next.muted };
    }
    case "final_question":
      return { ...next, questions: put(next.questions, message.question) };
    case "final_answer": {
      const question = next.questions.find((one) => one.id === message.question);
      if (!question) return next;
      const step = message.answer === "idea" ? null : (next.changes[question.card] ?? null);
      return {
        ...next,
        questions: next.questions.filter((one) => one !== question),
        settled:
          message.answer === null ? next.settled : { card: question.card, choice: message.answer, at: now, step },
      };
    }
    case "conflict_question": {
      const again = next.clashed?.question.id === message.question.id;
      return { ...next, clashes: put(next.clashes, message.question), clashed: again ? null : next.clashed };
    }
    case "conflict_answer": {
      const question = next.clashes.find((one) => one.id === message.question);
      if (!question) return next;
      const { answer } = message;
      return {
        ...next,
        clashes: next.clashes.filter((one) => one !== question),
        clashed: answer === null ? next.clashed : { question, choice: answer, at: now, step: next.lastStep },
      };
    }
    case "hand_up":
      return { ...next, hand: message.hand };
    case "hand_down":
      return next.hand?.id === message.hand ? { ...next, hand: null } : next;
    case "answer":
      return { ...next, answers: put(next.answers, message.answer), answeredAt: now };
    case "health":
      return { ...next, health: message };
    case "refused":
      return { ...next, refused: message };
    case "screen": {
      const came = { screen: message.screen, meeting: next.meeting?.id ?? null };
      const before = next.screens.find((one) => one.screen.id === message.screen.id);
      // A picture belongs to the meeting it first came in, also when it's deleted later.
      const screens = before
        ? next.screens.map((one) => (one === before ? { ...came, meeting: before.meeting } : one))
        : [...next.screens, came];
      return { ...next, screens };
    }
  }
}
