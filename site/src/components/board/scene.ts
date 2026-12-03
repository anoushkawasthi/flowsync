// What the board shows, worked out from what the page knows. Nothing here draws or moves anything.
//
// The left side shows one thing at a time. The right side gives every item the next free numbered place, and an item
// keeps its place for the whole meeting. An option has no place of its own while the question it belongs to has one:
// it shows there once it's chosen.

import {
  type Answer,
  brand,
  type Card,
  type CardId,
  type ConflictChoice,
  type ConflictQuestion,
  type DecisionId,
  type DecisionRecord,
  type FinalQuestion,
  type Hand,
  type Ms,
  type QuestionId,
  type SpeakerId,
  type Suggestion,
} from "@buildberry/contracts";
import { isOn, type Live } from "@/lib/live";
import { clock, count, day, spell } from "@/lib/words";

/** How many numbered places fit on one page of the record. */
export const PLACES = 12;
/** How long a question or a spoken answer stays large once the talk has moved on, counted in the meeting's sound. */
const QUESTION_STAYS_MS = 20_000;
const ANSWER_STAYS_MS = 30_000;
/** The most lines that were not heard to name one by one. */
const MOST_GAPS = 3;

export const AGENT = brand.agent.name;

export type Face = "listening" | "thinking" | "speaking" | "hand" | "still" | "off";
export interface AgentLook {
  word: string;
  under: string;
  face: Face;
  flag: "speaker-slash" | "pause" | "warning" | null;
  /** The sound or the program is behind, so nothing can be answered or asked until it's back. */
  behind: boolean;
  /** Something that doesn't work now, and what that means for the people here. */
  note: string | null;
}

/** A title, and the short names of what was turned down for it. */
export interface Title {
  text: string;
  out: string[];
}

export type Point =
  | { kind: "nothing"; id: string; text: string }
  | { kind: "item"; id: string; card: CardId; number: number; title: Title; gone: boolean; notes: string[] }
  | {
      kind: "options";
      id: string;
      number: number;
      title: Title;
      options: { card: CardId; text: string; notes: string[] }[];
    }
  | { kind: "asked"; id: string; text: string }
  | { kind: "sum"; id: string; final: number; ideas: number; open: number; lost: string[] };

/** One of the two decisions of a clash, as it's shown beside the other. */
export interface Side {
  title: string;
  /** Where it is and when it was decided. */
  label: string;
  /** Its record, to open it. Null until a new decision has one. */
  record: DecisionId | null;
  /** Its place in the record of this meeting, or 0. */
  number: number;
}

export type Slot =
  | { kind: "ask"; id: string; aloud: boolean }
  | { kind: "question"; id: string; question: FinalQuestion; rule: string; off: boolean }
  | { kind: "clash"; id: string; question: ConflictQuestion; rule: string; was: Side[]; now: Side; off: boolean }
  | { kind: "settled"; id: string; number: number; text: string; undo: number | null }
  | { kind: "clashed"; id: string; number: number; text: string; undo: number | null }
  | { kind: "hand"; id: string; hand: Hand; rule: string; title: Title }
  | { kind: "answer"; id: string; answer: Answer; rule: string; speaking: boolean; from: string | null };

export interface Row {
  number: number;
  card: Card;
  title: Title;
  look: "final" | "idea" | "job" | "open" | "off" | "wait";
  tag: string;
  gone: boolean;
  /** The raised hand is about this one. */
  lit: boolean;
  waiting: FinalQuestion | null;
  suggestion: Suggestion | null;
  undo: number | null;
}

export interface TalkLine {
  id: string;
  speaker: SpeakerId | null;
  who: string;
  words: string[];
}

export interface Scene {
  agent: AgentLook;
  point: Point;
  slot: Slot | null;
  talk: TalkLine[];
  rows: Row[];
  /** Which page of the record to show, from 0, and how many there are. */
  page: number;
  pages: number;
}

/** What this page alone knows. */
export interface Here {
  records: Record<DecisionId, DecisionRecord>;
  /** The person is asking something on this page. */
  asking: "typing" | "aloud" | null;
  /** The question that was last typed here, until it's answered. */
  typed: string | null;
  /** The question a person went back to. */
  back: QuestionId | null;
  page: number | null;
}

export const NOWHERE: Here = { records: {}, asking: null, typed: null, back: null, page: null };

const counts = (card: Card) => card.withdrawn === null;
const isDecision = (card: Card) => card.kind === "decision";
const byId = (live: Live, id: CardId | null) => (id === null ? undefined : live.cards.find((card) => card.id === id));

/** The card whose place this one shows in: the question it answers, or itself. */
function placeOf(live: Live, card: Card): Card | null {
  if (card.kind === "reason") return null;
  const parent = byId(live, card.parent);
  const answers = card.kind === "option" || card.kind === "idea" || card.kind === "decision";
  return answers && parent?.kind === "question" ? parent : card;
}

/** "WebSocket" out of "WebSocket, so that news arrives at once". Nothing if there's no short name in it. */
export function shortName(text: string): string | null {
  const first = text.split(/[,:;(]| so | because /)[0].trim();
  return first.length <= 24 && first.split(" ").length <= 3 ? first : null;
}

const optionsOf = (live: Live, question: Card) =>
  live.cards.filter((card) => card.parent === question.id && placeOf(live, card) === question);

function titleOf(live: Live, card: Card): Title {
  if (card.kind === "question") {
    const chosen = optionsOf(live, card).filter((one) => isDecision(one) && counts(one));
    if (chosen.length === 1) return titleOf(live, chosen[0]);
    if (chosen.length > 1) return { text: chosen.map((one) => one.text).join(" and "), out: [] };
  }
  if (!isDecision(card) || card.status === "replaced") return { text: card.text, out: [] };
  const parent = byId(live, card.parent);
  const others = parent?.kind === "question" ? optionsOf(live, parent) : [];
  const out = others.filter((one) => !isDecision(one)).map((one) => shortName(one.text));
  return { text: card.text, out: out.filter((name) => name !== null) };
}

export const recordTitle = ({ shared }: DecisionRecord): Title => ({
  text: shared.title,
  out: shared.rejected
    .map((one) => shortName(one.option))
    .filter((name) => name !== null && !shared.title.includes(name)) as string[],
});

/** Why this, or why not: the reasons that are joined to a card. */
function notesOf(live: Live, card: Card): string[] {
  const joined = live.links
    .filter((link) => link.withdrawn === null && link.target === card.id && ["supports", "rejects"].includes(link.kind))
    .map((link) => link.source);
  return live.cards
    .filter((one) => one.kind === "reason" && counts(one) && (one.parent === card.id || joined.includes(one.id)))
    .map((one) => one.text);
}

/** "Voice 2" until somebody says who it is. */
export function nameOf(live: Live, speaker: SpeakerId | null): string {
  const there = live.speakers.findIndex((one) => one.id === speaker);
  return live.speakers[there]?.name ?? (there < 0 ? "Someone" : `Voice ${there + 1}`);
}

// ---- the agent

const LOOKS = {
  listening: { word: "Listening", face: "listening", flag: null },
  thinking: { word: "Thinking", face: "thinking", flag: null },
  speaking: { word: "Speaking", face: "speaking", flag: null },
  muted: { word: "Muted", face: "still", flag: "speaker-slash" },
  not_listening: { word: "Paused", face: "off", flag: "pause" },
} as const;

function agentOf(live: Live): AgentLook {
  const who = `${AGENT}, ${brand.agent.label}`;
  const look = (word: string, face: Face, under = who, flag: AgentLook["flag"] = null, behind = false): AgentLook => ({
    word,
    under,
    face,
    flag,
    behind,
    note: behind ? null : noteOf(live),
  });
  if (!live.connected) {
    return live.ready
      ? look("Reconnecting", "off", `Can’t reach ${brand.product.name}. Trying again.`, "warning", true)
      : look("Connecting", "off", who, null, true);
  }
  const { meeting } = live;
  if (meeting === null) return look("No meeting", "off");
  if (!isOn(live)) {
    const range = `${clock(meeting.began_at)} to ${clock(meeting.began_at, meeting.length ?? 0)}`;
    return look("Meeting over", "off", range);
  }
  const sound = live.health?.sound;
  if (sound?.state === "reconnecting")
    return look("Reconnecting", "off", "Sound is kept for 60 seconds", "warning", true);
  if (sound?.state === "catching_up") {
    return look("Catching up", "off", `Hearing the last ${spell(sound.behind)}`, null, true);
  }
  if (live.agent === "not_listening") return look("Paused", "off", "Not listening, nothing is saved", "pause");
  if (live.agent === "speaking") return look("Speaking", "speaking");
  if (live.hand) return look("Hand up", "hand");
  const { word, face, flag } = LOOKS[live.agent];
  return look(word, face, live.agent === "muted" ? "Still listening, won’t speak" : who, flag);
}

function noteOf(live: Live): string | null {
  if (!live.health || !isOn(live)) return null;
  const broken = live.health.services.find((one) => one.state === "down");
  return broken ? broken.note || `${broken.label} doesn’t work right now.` : null;
}

// ---- the record

function rowOf(live: Live, card: Card, number: number): Row {
  const inside = card.kind === "question" ? [card, ...optionsOf(live, card)] : [card];
  const ids = inside.map((one) => one.id);
  const waiting = live.questions.findLast((one) => ids.includes(one.card)) ?? null;
  const asked = waiting && inside.find((one) => one.id === waiting.card);
  const chosen = inside.find((one) => isDecision(one) && counts(one));
  const shown = asked ?? chosen ?? card;
  const changed = live.lastChanged;
  const row: Row = {
    number,
    card,
    title: asked ? titleOf(live, asked) : titleOf(live, card),
    look: "idea",
    tag: "Idea",
    gone: false,
    lit: false,
    waiting,
    suggestion: live.suggestions.find((one) => aboutOne(one, ids)) ?? null,
    undo: changed !== null && ids.includes(changed) ? (live.changes[changed] ?? null) : null,
  };
  const say = (look: Row["look"], tag: string, gone = false): Row => ({ ...row, look, tag, gone });
  if (waiting) return say("wait", "Final?");
  const clash = clashOf(live);
  if (clash && ids.includes(clash.card)) return say("wait", "Clash");
  if (row.suggestion) return say("wait", "Change?");
  if (!counts(card)) return say("off", "Taken off", true);
  switch (shown.kind) {
    case "decision":
      if (shown.status === "replaced") return say("off", "Replaced", true);
      return shown.status === "needs_another_look" ? say("wait", "Look again") : say("final", "Final");
    case "question":
      return shown.status === "done" ? say("off", "Answered") : say("open", "Open");
    case "job":
      return shown.status === "done" ? say("off", "Done") : say("job", shown.owner ?? "No owner");
    default:
      return row;
  }
}

/** The clash the board asks about now, if this program asks about clashes. */
const clashOf = (live: Live): ConflictQuestion | null =>
  live.features.includes("conflict_question") ? (live.clashes.at(-1) ?? null) : null;

function aboutOne({ action }: Suggestion, ids: CardId[]): boolean {
  if (action.op === "change") return ids.includes(action.card);
  if (action.op === "withdraw") return ids.includes(action.target);
  return action.op === "link" && (ids.includes(action.source) || ids.includes(action.target));
}

// ---- the one large thing

/** The newest thing that was said. Of things that came together, the first one is what it was about. */
function newest(live: Live): Card | null {
  const fresh = live.cards.filter(
    (card) => card.kind !== "reason" && !(isDecision(card) && card.status === "replaced"),
  );
  const last = fresh.at(-1);
  return last ? (fresh.find((card) => card.added_at === last.added_at) ?? last) : null;
}

/** When the last of these lines ended, in the meeting's sound. */
const heardUntil = (live: Live, lines: string[]): Ms =>
  live.lines.reduce((last, line) => (lines.includes(line.id) ? Math.max(last, line.end) : last), 0);

const placesOf = (live: Live) => live.cards.filter((card) => placeOf(live, card) === card);

/** The numbered place of a card, or of what it belongs to. 0 if it has none. */
export function numberOfCard(live: Live, id: CardId): number {
  const card = byId(live, id);
  const place = card && (placeOf(live, card) ?? placeOf(live, byId(live, card.parent) ?? card));
  return place ? placesOf(live).indexOf(place) + 1 : 0;
}

export function sceneOf(live: Live, here: Here = NOWHERE): Scene {
  const agent = agentOf(live);
  const rows = placesOf(live).map((card, i) => rowOf(live, card, i + 1));
  const numberOf = (card: Card) => numberOfCard(live, card.id);
  const item = (card: Card, notes = true): Point => ({
    kind: "item",
    id: card.id,
    card: card.id,
    number: numberOf(card),
    // What was turned down is named in the record. Here the title stays as it was when it's settled.
    title: { text: titleOf(live, card).text, out: [] },
    gone: !counts(card),
    notes: notes ? notesOf(live, card) : [],
  });

  const { hand, meeting } = live;
  const over = meeting !== null && !isOn(live);
  const last = newest(live);
  const answer = live.answers.at(-1) ?? null;
  const speaking = answer !== null && (answer.voice === "speaking" || answer.voice === "waiting") && !over;
  const movedOn = (question: FinalQuestion) =>
    last !== null && last.id !== question.card && last.added_at > heardUntil(live, question.lines) + QUESTION_STAYS_MS;
  const question =
    live.questions.find((one) => one.id === here.back) ??
    live.questions.findLast((one) => over || !movedOn(one)) ??
    null;
  const asked = question && byId(live, question.card);
  const clash = clashOf(live);
  const clashCard = clash && byId(live, clash.card);
  const { settled, clashed } = live;
  const clashedCard = clashed && byId(live, clashed.question.card);
  const clashedStays =
    clashed &&
    clashedCard &&
    (settled === null || settled.at <= clashed.at) &&
    (over ? clashed.at >= (meeting.length ?? 0) : last === null || last.added_at <= clashed.at);
  const settledCard = settled && byId(live, settled.card);
  // After the meeting, only what was settled after it still shows.
  const settledStays =
    settled &&
    settledCard &&
    (over ? settled.at >= (meeting.length ?? 0) : last === null || last.added_at <= settled.at);
  const answerStays =
    answer !== null &&
    !over &&
    live.answeredAt !== null &&
    (live.at ?? 0) - live.answeredAt < ANSWER_STAYS_MS &&
    (last === null || last.added_at <= live.answeredAt) &&
    (settled === null || settled.at <= live.answeredAt);

  const askQuestion = (one: FinalQuestion, about: Card): Slot => ({
    kind: "question",
    id: one.id,
    question: one,
    rule: over ? `Still waiting: number ${numberOf(about)}, ${about.text}` : one.text,
    off: agent.behind,
  });
  const answerSlot = (one: Answer, aloud: boolean): Slot => ({
    kind: "answer",
    id: one.id,
    answer: one,
    rule: aloud ? `${AGENT} says` : one.voice === "cut_off" ? `${AGENT} was stopped` : `${AGENT} said`,
    speaking: aloud,
    from: basedOn(one, here),
  });

  // What was said last, or what the question is about.
  const usual = (): Point => {
    if (agent.word === "Connecting") return { kind: "nothing", id: "connecting", text: "" };
    if (meeting === null) return { kind: "nothing", id: "none", text: "No meeting has started yet." };
    if (over) {
      return {
        kind: "sum",
        id: "sum",
        final: live.cards.filter((card) => isDecision(card) && counts(card) && card.status !== "replaced").length,
        ideas: rows.filter((row) => row.card.kind === "idea" && counts(row.card)).length,
        open: rows.filter((row) => row.look === "open").length,
        lost: lostOf(live),
      };
    }
    if (last === null) return { kind: "nothing", id: "first", text: "Decisions will appear here as you talk." };
    const place = placeOf(live, last);
    if (place?.kind === "question" && !optionsOf(live, place).some((one) => isDecision(one) && counts(one))) {
      const options = optionsOf(live, place).filter(counts);
      if (options.length > 0) {
        return {
          kind: "options",
          id: place.id,
          number: numberOf(place),
          title: { text: place.text, out: [] },
          options: options.map((one) => ({ card: one.id, text: one.text, notes: notesOf(live, one) })),
        };
      }
    }
    return item(last);
  };

  let point: Point;
  let slot: Slot | null = null;
  if (here.asking) {
    point = usual();
    if (point.kind === "options" && last) point = item(last, false);
    slot = { kind: "ask", id: `ask-${here.asking}`, aloud: here.asking === "aloud" };
  } else if (hand && !over) {
    const about = byId(live, hand.card);
    const talk = live.lines.find((line) => line.id === hand.lines.at(-1));
    point = about ? item(about, false) : { kind: "asked", id: hand.id, text: talk?.text ?? "" };
    slot = { kind: "hand", id: hand.id, hand, ...handWords(live, hand, rows, here) };
  } else if (answer && speaking) {
    point = answer.question
      ? { kind: "asked", id: answer.id, text: answer.question }
      : last
        ? item(last, false)
        : usual();
    slot = answerSlot(answer, true);
  } else if (live.agent === "thinking" && !over && !agent.behind && (here.typed !== null || live.lines.length > 0)) {
    point = { kind: "asked", id: "thinking", text: here.typed ?? live.lines.at(-1)?.text ?? "" };
  } else if (clash && clashCard) {
    point = over ? usual() : item(clashCard, false);
    slot = clashSlot(live, clash, clashCard, agent.behind);
  } else if (question && asked) {
    point = over ? usual() : item(asked, false);
    slot = askQuestion(question, asked);
  } else if (answer && answerStays) {
    point = answer.question
      ? { kind: "asked", id: answer.id, text: answer.question }
      : last
        ? item(last, false)
        : usual();
    slot = answerSlot(answer, false);
  } else if (clashed && clashedCard && clashedStays) {
    point = over ? usual() : item(clashedCard, false);
    slot = {
      kind: "clashed",
      id: `clashed-${clashed.question.id}`,
      number: numberOf(clashedCard),
      text: CLASHED[clashed.choice],
      undo: clashed.step,
    };
  } else if (settled && settledCard && settledStays) {
    point = over ? usual() : item(settledCard, false);
    slot = {
      kind: "settled",
      id: `settled-${settled.card}`,
      number: numberOf(settledCard),
      text: settledWords(settled.choice, settledCard),
      undo: settled.step,
    };
  } else {
    point = usual();
  }

  const litNumber =
    slot?.kind === "hand"
      ? litRow(live, slot.hand, rows)
      : slot?.kind === "clash"
        ? (slot.was[0]?.number ?? null)
        : null;
  for (const row of rows) row.lit = row.number === litNumber;
  const pages = Math.max(1, Math.ceil(rows.length / PLACES));
  const page = Math.min(pages - 1, litNumber ? Math.floor((litNumber - 1) / PLACES) : (here.page ?? pages - 1));
  return { agent, point, slot, talk: over ? [] : talkOf(live), rows, page, pages };
}

const CLASHED: Record<ConflictChoice, string> = {
  replace: "Replaced. The new one counts.",
  keep_both: "Both kept, and linked.",
  cancel: "Cancelled. It’s an idea again.",
};

function clashSlot(live: Live, clash: ConflictQuestion, card: Card, behind: boolean): Slot {
  const began = live.meeting?.began_at;
  const was = clash.against.map((older): Side => {
    const there = live.cards.find((one) => one.record === older.record && one.id !== card.id && counts(one));
    const number = there ? numberOfCard(live, there.id) : 0;
    const when =
      began && day(older.decided_at) === day(began)
        ? `settled at ${clock(older.decided_at)}`
        : `from ${day(older.decided_at)}`;
    return {
      // The words it has in its place in the record, so it's found where it was.
      title: there?.text ?? older.title,
      label: number ? `Number ${number}, ${when}` : when[0].toUpperCase() + when.slice(1),
      record: older.record,
      number,
    };
  });
  const number = numberOfCard(live, card.id);
  return {
    kind: "clash",
    id: clash.id,
    question: clash,
    rule:
      clash.against.length === 1 ? clash.against[0].reason : `Goes against ${count(was.length, "earlier decision")}`,
    was,
    now: { title: card.text, label: number ? `Number ${number}, now` : "Now", record: card.record, number },
    off: behind,
  };
}

function settledWords(choice: "final" | "idea" | "not_a_decision", card: Card): string {
  if (choice === "idea") return "Kept as an idea.";
  if (choice === "not_a_decision") return "Taken off the board.";
  return card.owner ? `Final. ${card.owner} looks after it.` : "Final. Nobody owns it yet.";
}

function lostOf(live: Live): string[] {
  const { meeting, gaps } = live;
  if (!meeting || gaps.length === 0) return [];
  if (gaps.length > MOST_GAPS) {
    const all = gaps.reduce((sum, gap) => sum + gap.end - gap.start, 0);
    return [`${spell(all)} not heard, in ${count(gaps.length, "piece")}`];
  }
  return gaps.map((gap) => `${spell(gap.end - gap.start)} not heard, from ${clock(meeting.began_at, gap.start)}`);
}

/** The place the raised hand is about: the earlier decision, or the thing that was left. */
function litRow(live: Live, hand: Hand, rows: Row[]): number | null {
  const about =
    hand.reason === "against_a_decision"
      ? live.cards.find((card) => hand.record !== null && card.record === hand.record && card.id !== hand.card)
      : byId(live, hand.card);
  const place = about && placeOf(live, about);
  return rows.find((row) => row.card === place)?.number ?? null;
}

function handWords(live: Live, hand: Hand, rows: Row[], here: Here): { rule: string; title: Title } {
  const number = litRow(live, hand, rows);
  const record = hand.record === null ? undefined : here.records[hand.record];
  const row = rows.find((one) => one.number === number);
  const title = row?.title ?? (record ? recordTitle(record) : { text: byId(live, hand.card)?.text ?? "", out: [] });
  if (hand.reason === "no_owner") return { rule: "This is final, and nobody looks after it", title };
  if (hand.reason === "left_open") return { rule: "This was left without an answer", title };
  if (row) {
    const at = record ? `, settled at ${clock(record.shared.decided_at)}` : "";
    return { rule: `Goes against number ${row.number}${at}`, title };
  }
  if (record) return { rule: `Goes against a decision from ${day(record.shared.decided_at)}`, title };
  return { rule: "Goes against", title: { text: "An earlier decision", out: [] } };
}

function basedOn(answer: Answer, here: Here): string | null {
  const known = answer.records.map((id) => here.records[id]).filter((one) => one !== undefined);
  if (known.length === 0) return null;
  return known.map(({ shared }) => `${shared.title}, ${day(shared.decided_at)}`).join(" · ");
}

// ---- the talk

function talkOf(live: Live): TalkLine[] {
  return live.lines.slice(-2).map((line) => ({
    id: line.id,
    speaker: line.speaker,
    who: nameOf(live, line.speaker),
    words: line.text.split(/\s+/).filter(Boolean),
  }));
}

/** Changes exactly when something on the board should move. */
export const keyOf = ({ agent, point, slot, rows, page }: Scene): string =>
  JSON.stringify([
    agent.word,
    point,
    slot && [
      slot.kind,
      slot.id,
      slot.kind === "answer" && slot.speaking,
      (slot.kind === "question" || slot.kind === "clash") && slot.off,
    ],
    rows.map((row) => [row.title, row.gone, row.lit]),
    page,
  ]);
