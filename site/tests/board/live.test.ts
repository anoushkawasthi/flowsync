import type { Board, Snapshot } from "@buildberry/contracts";
import board from "@buildberry/contracts/samples/meeting/board.json";
import { expect, test } from "vitest";
import { type Live, saved, take } from "@/lib/live";
import { at, EVENTS, OTHERS, play } from "../sample";

const last = EVENTS.at(-1) as Snapshot;

/** What everybody sees, without what only an open page knows. */
const shown = ({ cards, links, speakers, lines, gaps, questions, hand, answers, agent, suggestions }: Live) => ({
  cards,
  links,
  speakers,
  lines,
  gaps,
  questions,
  hand,
  answers,
  agent,
  suggestions,
});

test("the steps of the sample meeting end in its board", () => {
  const live = play(EVENTS.slice(0, -1));
  expect({ cards: live.cards, links: live.links }).toEqual({
    cards: (board as unknown as Board).cards,
    links: (board as unknown as Board).links,
  });
});

test("a page that heard everything shows the same as one that opens at the end", () => {
  expect(shown(play(EVENTS.slice(0, -1)))).toEqual(shown(saved(last)));
});

test("a line that comes again takes the place of what was heard before", () => {
  expect(at(4400).lines).toHaveLength(1);
  expect(at(7500).lines).toHaveLength(1);
  expect(at(7500).lines[0].text).toMatch(/khana ready hai\?$/);
});

test("making something final can be undone, and the undo closes the message about it", () => {
  const live = at(38_400);
  expect(live.settled).toMatchObject({ card: "card-polling", choice: "final", step: 8 });
  const card = live.cards.find((one) => one.id === "card-polling");
  if (!card) throw new Error("no card");
  const undone = take(live, {
    type: "step",
    at: 39_000,
    step: { number: 9, at: 39_000, author: { kind: "person", name: null }, lines: [], action: { op: "undo", step: 8 } },
    cards: [{ ...card, kind: "option", status: null }],
    links: [],
  });
  expect(undone.settled).toBeNull();
  expect(undone.lastChanged).toBeNull();
});

test("the voice stays muted while it thinks, and over a lost connection", () => {
  const muted = play([{ type: "agent", at: 1, state: "muted" }], at(40_000));
  const thinking = play([{ type: "agent", at: 2, state: "thinking" }], muted);
  expect(thinking.muted).toBe(true);
  expect(play([{ ...last, agent: "thinking" }], thinking).muted).toBe(true);
  expect(play([{ type: "agent", at: 3, state: "listening" }], thinking).muted).toBe(false);
});

test("every kind of message is taken in", () => {
  const live = play(OTHERS, at(40_000));
  expect(live.gaps).toHaveLength(1);
  expect(live.refused?.because).toBe("changed_since");
  expect(live.health?.sound.state).toBe("reconnecting");
});
