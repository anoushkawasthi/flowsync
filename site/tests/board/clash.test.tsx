// @vitest-environment jsdom
import type { Card, ConflictChoice, Snapshot, ToPage } from "@buildberry/contracts";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { Board } from "@/components/board/board";
import { sceneOf } from "@/components/board/scene";
import type { Live } from "@/lib/live";
import { at, EVENTS, play, RECORDS } from "../sample";

vi.stubGlobal("fetch", async () => Response.json(Object.values(RECORDS)));

const QUESTION = "question-clash-1";
const PUSH: Card = {
  id: "card-push",
  kind: "decision",
  text: "Push order news over WebSocket",
  status: "final",
  parent: null,
  owner: null,
  due: null,
  place: null,
  record: null,
  author: { kind: "person", name: null },
  added_at: 60_000,
  lines: [],
  locked: false,
  withdrawn: null,
};

const person = { kind: "person" as const, name: null };
const step = (number: number, cards: Card[], action: object): ToPage =>
  ({
    type: "step",
    at: 60_000,
    step: { number, at: 60_000, author: person, lines: [], action },
    cards,
    links: [],
  }) as ToPage;

const asked: ToPage = {
  type: "conflict_question",
  at: 60_100,
  question: {
    id: QUESTION,
    card: "card-push",
    against: [
      {
        record: "decision-poll-for-orders",
        title: "Polling for order updates",
        decided_at: "2026-11-30T15:00:29.200000+05:30",
        reason: "Order news was settled as polling every five seconds, and this sends it over WebSocket.",
      },
    ],
  },
};

/** A meeting where the new decision was just made final, and the board asks about it. */
const clashed = (): Live =>
  play([step(15, [PUSH], { op: "add", card: "card-push", kind: "decision", text: PUSH.text }), asked], at(60_000));

/** What the hub sends when somebody answers. */
function answered(answer: ConflictChoice | null): ToPage[] {
  const polling = at(60_000).cards.find((card) => card.id === "card-polling") as Card;
  const steps: ToPage[] =
    answer === "replace"
      ? [step(16, [], { op: "link" }), step(17, [{ ...polling, status: "replaced" }], { op: "change" })]
      : answer === "keep_both"
        ? [step(16, [], { op: "link" })]
        : answer === "cancel"
          ? [step(16, [{ ...PUSH, kind: "idea", status: null } as Card], { op: "undo", step: 15 })]
          : [];
  return [...steps, { type: "conflict_answer", at: 60_500, question: QUESTION, answer }];
}

function show(live: Live, readOnly = false) {
  const ask = vi.fn(() => "request");
  const page = render(<Board live={live} readOnly={readOnly} ask={ask} onLeave={() => undefined} />);
  const go = (next: Live) =>
    page.rerender(<Board live={next} readOnly={readOnly} ask={ask} onLeave={() => undefined} />);
  return { ask, go };
}
const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const there = (name: string | RegExp) => screen.queryByRole("button", { name }) !== null;

test("the board shows both decisions side by side, and each one opens", () => {
  show(clashed());
  const pair = screen.getByRole("list", { name: "The two decisions" });
  const [older, newer] = within(pair).getAllByRole("listitem");
  expect(older.textContent?.trim()).toBe("Number 1, settled at 15:00The page asks every five seconds");
  expect(newer.textContent).toContain("Push order news over WebSocket");
  expect(within(older).getByRole("link").getAttribute("href")).toBe("/decision?id=decision-poll-for-orders");
  expect(screen.getByText(/settled as polling every five seconds/)).toBeTruthy();
  expect(screen.getByText("Replace, keep both, or cancel?")).toBeTruthy();
});

test("each answer is one press", async () => {
  const { ask } = show(clashed());
  await press("Keep both");
  expect(ask).toHaveBeenLastCalledWith({ type: "answer_conflict", by: null, question: QUESTION, answer: "keep_both" });
  await press("Cancel");
  expect(ask).toHaveBeenLastCalledWith(expect.objectContaining({ answer: "cancel" }));
  await press("Replace");
  expect(ask).toHaveBeenLastCalledWith(expect.objectContaining({ answer: "replace" }));
});

test("the older decision lights up in its place, and the new one waits", () => {
  const { rows, slot } = sceneOf(clashed());
  expect(slot?.kind).toBe("clash");
  expect(rows.find((row) => row.card.id === "card-food-ready")?.lit).toBe(true);
  expect(rows.find((row) => row.card.id === "card-push")).toMatchObject({ look: "wait", tag: "Clash" });
});

test.each([
  ["replace", "Replaced. The new one counts."],
  ["keep_both", "Both kept, and linked."],
  ["cancel", "Cancelled. It’s an idea again."],
] as const)("%s closes the question and says what it did, with Undo", (answer, words) => {
  const { go } = show(clashed());
  go(play(answered(answer), clashed()));
  expect(there("Replace")).toBe(false);
  expect(screen.getByText(words)).toBeTruthy();
  expect(there("Undo")).toBe(true);
});

test("a question that closes without an answer just goes", () => {
  const { go } = show(clashed());
  const live = play(answered(null), clashed());
  go(live);
  expect(there("Replace")).toBe(false);
  expect(there("Undo")).toBe(false);
  expect(live.clashes).toEqual([]);
});

test("a page that opened later asks the same, and closes with the others", () => {
  const last = EVENTS.at(-1) as Snapshot;
  if (asked.type !== "conflict_question" || !last.meeting) throw new Error("the sample has a meeting");
  const later = play([
    EVENTS[0],
    {
      ...last,
      meeting: { ...last.meeting, length: null },
      board: { ...last.board, cards: [...last.board.cards, PUSH] },
      conflict_questions: [asked.question],
    },
  ]);
  const first = clashed();
  expect(sceneOf(later).slot).toMatchObject({ kind: "clash", id: QUESTION });
  expect(sceneOf(first).slot).toMatchObject({ kind: "clash", id: QUESTION });
  const [one, other] = [play(answered("replace"), first), play(answered("replace"), later)];
  expect([one.clashes, other.clashes]).toEqual([[], []]);
  expect(sceneOf(one).slot).toMatchObject({ kind: "clashed", text: "Replaced. The new one counts." });
  expect(sceneOf(other).slot).toMatchObject({ kind: "clashed", text: "Replaced. The new one counts." });
});

test("an answer that came too late says why", () => {
  const { go } = show(clashed());
  go(
    play(
      [
        ...answered("keep_both"),
        {
          type: "refused",
          at: 60_600,
          request: "request",
          because: "not_found",
          message: "That question is already closed.",
        },
      ],
      clashed(),
    ),
  );
  expect(screen.getByRole("alert").textContent).toBe("That question is already closed.");
});

test("undo takes the whole answer back, and the board asks again", async () => {
  const { ask, go } = show(clashed());
  const live = play(answered("replace"), clashed());
  go(live);
  await press("Undo");
  expect(ask).toHaveBeenLastCalledWith({ type: "undo", by: null, step: 17 });
  const polling = live.cards.find((card) => card.id === "card-polling") as Card;
  go(play([step(18, [{ ...polling, status: "final" }], { op: "undo", step: 17 }), { ...asked, at: 61_000 }], live));
  expect(there("Replace")).toBe(true);
  expect(there("Undo")).toBe(false);
});

test("the clash comes before Final, or just an idea?", () => {
  const live = play([step(15, [PUSH], { op: "add" }), asked], at(32_000));
  expect(live.questions).toHaveLength(1);
  expect(sceneOf(live).slot?.kind).toBe("clash");
});

test("nothing shows when the program doesn't ask about clashes", () => {
  const off = play([{ type: "hello", at: null, page: "page-laptop", features: ["final_question"] }], clashed());
  expect(sceneOf(off).slot).toBeNull();
  show(off);
  expect(there("Replace")).toBe(false);
});

test("a page that only shows the meeting doesn't ask", () => {
  show(clashed(), true);
  expect(there("Replace")).toBe(false);
});
