import type { Card, CardId, Snapshot } from "@buildberry/contracts";
import { expect, test } from "vitest";
import { type Here, keyOf, NOWHERE, sceneOf, shortName } from "@/components/board/scene";
import { type Live, saved } from "@/lib/live";
import { answer, at, EVENTS, hand, health, moments, play, RECORDS } from "../sample";

const here: Here = { ...NOWHERE, records: RECORDS };
const scene = (live: Live, changes: Partial<Here> = {}) => sceneOf(live, { ...here, ...changes });
const over = () => saved(EVENTS.at(-1) as Snapshot);

const card = (number: number, changes: Partial<Card> = {}): Card => ({
  ...at(50_000).cards[0],
  id: `card-more-${number}`,
  kind: "idea",
  status: null,
  text: `Idea ${number}`,
  added_at: 60_000 + number,
  lines: [],
  ...changes,
});

test("an item keeps its numbered place for the whole meeting", () => {
  const places = new Map<number, CardId>();
  for (const live of moments()) {
    const { rows } = scene(live);
    expect(rows.map((row) => row.number)).toEqual(rows.map((_, i) => i + 1));
    for (const row of rows) {
      expect(places.get(row.number) ?? row.card.id).toBe(row.card.id);
      places.set(row.number, row.card.id);
    }
  }
  expect(places.size).toBe(7);
});

test("the answer to a question shows in the question's place, with what was turned down", () => {
  expect(scene(at(30_000)).rows).toMatchObject([{ tag: "Open", title: { out: [] } }]);
  expect(scene(at(41_000)).rows).toMatchObject([
    { tag: "Final", look: "final", title: { text: "The page asks every five seconds", out: ["WebSocket"] } },
  ]);
});

test("the tags say what became of each item", () => {
  expect(scene(over()).rows.map((row) => row.tag)).toEqual([
    "Final",
    "Idea",
    "Kabir",
    "Taken off",
    "Final",
    "Replaced",
    "Open",
  ]);
});

test("the large area shows one thing, and the first of these that there is", () => {
  const now = (ms: number) => {
    const { point, slot } = scene(at(ms));
    return [point.kind, slot?.kind ?? null];
  };
  expect(now(8_000)).toEqual(["nothing", null]);
  expect(now(9_000)).toEqual(["item", null]);
  expect(now(16_000)).toEqual(["options", null]);
  expect(now(31_800)).toEqual(["item", "question"]);
  expect(now(38_400)).toEqual(["item", "settled"]);
  expect(now(50_000)).toEqual(["item", null]);
  expect(now(67_900)).toEqual(["asked", null]);
  expect(now(69_900)).toEqual(["asked", "answer"]);
  expect(now(89_800)).toEqual(["item", "hand"]);
  expect(now(99_300)).toEqual(["item", "answer"]);
  expect(now(122_600)).toEqual(["item", "question"]);
  expect(now(142_000)).toEqual(["sum", null]);
});

test("a question that nobody answers steps back when the talk moves on, and a person can go back to it", () => {
  const asked = at(35_000);
  const soon = play([], { ...asked, cards: [...asked.cards, card(1, { added_at: 40_000 })] });
  expect(scene(soon).slot?.kind).toBe("question");
  const later = { ...asked, cards: [...asked.cards, card(1, { added_at: 60_000 })] };
  expect(scene(later).slot).toBeNull();
  expect(scene(later).rows[0]).toMatchObject({ tag: "Final?", waiting: { id: "question-1" } });
  expect(scene(later, { back: "question-1" }).slot?.kind).toBe("question");
});

test("every state of the agent has its own word", () => {
  const live = at(60_000);
  const word = (next: Live) => scene(next).agent.word;
  const agent = (state: Live["agent"]) => play([{ type: "agent", at: null, state }], live);
  expect(word(live)).toBe("Listening");
  expect(word(agent("thinking"))).toBe("Thinking");
  expect(word(agent("speaking"))).toBe("Speaking");
  expect(word(agent("muted"))).toBe("Muted");
  expect(word(agent("not_listening"))).toBe("Paused");
  expect(word(at(90_000))).toBe("Hand up");
  expect(word(play([health(live, { state: "reconnecting" })], live))).toBe("Reconnecting");
  expect(word(play([health(live, { state: "catching_up", behind: 40_000 })], live))).toBe("Catching up");
  expect(word({ ...live, connected: false })).toBe("Reconnecting");
  expect(word(over())).toBe("Meeting over");
});

test("nothing can be answered while the sound or the program is behind", () => {
  const asked = at(35_000);
  expect(scene(asked).slot).toMatchObject({ kind: "question", off: false });
  for (const behind of [play([health(asked, { state: "reconnecting" })], asked), { ...asked, connected: false }]) {
    expect(scene(behind).agent.behind).toBe(true);
    expect(scene(behind).slot).toMatchObject({ kind: "question", off: true });
  }
  const catching = play([health(asked, { state: "catching_up", behind: 40_000 })], asked);
  expect(scene(catching).agent.under).toBe("Hearing the last 40 seconds");
});

test("a service that's down is named in the program's own words", () => {
  const live = at(60_000);
  const note = "Can't speak right now. Answers are written here.";
  const down = health(live, {}, { services: [{ name: "voice", label: "Voice", state: "down", note }] });
  expect(scene(play([down], live)).agent.note).toBe(note);
});

test("a raised hand lights the decision it's about in its place", () => {
  const live = play([hand({ record: "decision-poll-for-orders", card: "card-graphql" })], at(88_000));
  const { slot, rows } = scene(live);
  expect(slot).toMatchObject({ kind: "hand", title: { text: "The page asks every five seconds", out: ["WebSocket"] } });
  expect(slot?.kind === "hand" && slot.rule).toMatch(/^Goes against number 1, settled at \d\d:\d\d$/);
  expect(rows.filter((row) => row.lit).map((row) => row.number)).toEqual([1]);
});

test("a raised hand about an earlier meeting brings its decision", () => {
  const { slot, rows } = scene(at(89_800));
  expect(slot).toMatchObject({ kind: "hand", title: { out: ["GraphQL"] } });
  expect(rows.some((row) => row.lit)).toBe(false);
  expect(scene(at(89_800), { records: {} }).slot).toMatchObject({ title: { text: "An earlier decision" } });
});

test("a raised hand about an owner or an open question says so", () => {
  const live = at(60_000);
  const rule = (reason: "no_owner" | "left_open") => {
    const { slot } = scene(play([hand({ reason, card: "card-polling" })], live));
    return slot?.kind === "hand" && slot.rule;
  };
  expect(rule("no_owner")).toBe("This is final, and nobody looks after it");
  expect(rule("left_open")).toBe("This was left without an answer");
});

test("an answer names the records behind it, and a written one isn't being spoken", () => {
  const live = at(60_000);
  expect(scene(play([answer({})], live)).slot).toMatchObject({ speaking: true, from: expect.stringMatching(/REST/) });
  const written = scene(play([answer({ voice: "off" })], live)).slot;
  expect(written).toMatchObject({ kind: "answer", speaking: false });
});

test("the thirteenth item starts a second page, and the hand turns back to its decision", () => {
  const live = at(60_000);
  const many = { ...live, cards: [...live.cards, ...Array.from({ length: 10 }, (_, i) => card(i))] };
  expect(scene(many)).toMatchObject({ page: 1, pages: 2 });
  expect(scene(many, { page: 0 }).page).toBe(0);
  expect(scene(play([hand({ record: "decision-poll-for-orders" })], many)).page).toBe(0);
});

test("the end counts what came of it, and names what wasn't heard", () => {
  const live = { ...over(), gaps: [{ start: 60_000, end: 180_000 }] };
  expect(scene(live).point).toMatchObject({ final: 2, ideas: 1, open: 1, lost: ["2 minutes not heard, from 15:01"] });
});

test("the health that comes every second doesn't move anything", () => {
  const live = at(60_000);
  const next = play([{ ...health(live, { level: 0.7 }), at: 61_000 } as never], live);
  expect(keyOf(scene(next))).toBe(keyOf(scene(live)));
});

test("a short name is taken out of a longer option, or none is", () => {
  expect(shortName("WebSocket, so that news arrives at once")).toBe("WebSocket");
  expect(shortName("Redis")).toBe("Redis");
  expect(shortName("Ask the server for news every time somebody looks")).toBeNull();
});
