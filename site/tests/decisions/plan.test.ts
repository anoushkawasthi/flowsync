import type { DecisionRecord } from "@buildberry/contracts";
import { expect, test } from "vitest";
import { idOf } from "@/components/decisions/decisions";
import { type Plan, planOf, roomOf } from "@/components/decisions/plan";
import { RECORDS } from "../sample";
import { MANY, MEETINGS, made } from "./many";

const sample = Object.values(RECORDS);
const nodeOf = (plan: Plan, id: string) => {
  const found = plan.nodes.find((one) => idOf(one.record) === `decision-${id}`);
  if (!found) throw new Error(`${id} isn't on the map`);
  return found;
};
const lines = (plan: Plan) => plan.lines.map((one) => one.id.replaceAll("decision-", "")).sort();

/** Every straight piece of a line. */
function piecesOf(path: string) {
  const steps = [...path.matchAll(/([MHV])(-?[\d.]+)(?: (-?[\d.]+))?/g)];
  let [x, y] = [0, 0];
  return steps.flatMap(([, how, first, second]) => {
    const from = { x, y };
    if (how === "M") [x, y] = [Number(first), Number(second)];
    else if (how === "H") x = Number(first);
    else y = Number(first);
    return how === "M" ? [] : [{ from, to: { x, y } }];
  });
}

test("there's a column for each meeting, oldest first, whatever order the records come in", () => {
  const plan = planOf([...MANY].reverse(), MEETINGS);
  expect(plan.meetings.map((one) => one.name)).toEqual([...MEETINGS].reverse().map((one) => one.title));
  expect(plan.meetings.map((one) => one.x)).toEqual(plan.meetings.map((one) => one.x).sort((a, b) => a - b));
  for (const { record, column } of plan.nodes) expect(plan.meetings[column].id).toBe(record.shared.meeting_id);
  expect(plan).toEqual(planOf(MANY, MEETINGS));
});

test("decisions without a meeting are together by their day", () => {
  const day = (id: string, decided_at: string) => made(id, { decided_at });
  const all = [
    day("a", "2026-11-02T10:00:00+05:30"),
    day("b", "2026-11-02T18:00:00+05:30"),
    day("c", "2026-11-03T10:00:00+05:30"),
  ];
  const plan = planOf(all, []);
  expect(plan.meetings.map((one) => [one.date, one.name])).toEqual([
    ["2 Nov", ""],
    ["3 Nov", ""],
  ]);
});

test("the sample's lines are the one that replaced another and the one that depends on another", () => {
  expect(lines(planOf(sample, []))).toEqual([
    "join rest-api poll-for-orders",
    "swap photos-on-disk photos-in-object-storage",
  ]);
});

test("every tie of a large map has one line, from the older decision to the newer one", () => {
  const plan = planOf(MANY, MEETINGS);
  const all = lines(plan);
  expect(new Set(all).size).toBe(all.length);
  expect(all.filter((id) => !id.startsWith("join"))).toEqual([
    "clash polling kitchen-push",
    "swap jwt sessions",
    "swap photos-disk photos-storage",
  ]);
  expect(all.filter((id) => id.startsWith("join"))).toHaveLength(MANY.flatMap((one) => one.shared.depends_on).length);
});

test("the word on a line never covers a decision, also between two meetings in a row", () => {
  const held = (id: string, date: string, ties: Partial<DecisionRecord["shared"]>) =>
    made(id, { decided_at: `2026-11-${date}T10:00:00+05:30`, covers: { files: [], areas: ["API"] }, ...ties });
  const inARow = [
    held("a", "02", { status: "replaced", replaced_by: "decision-b" }),
    held("b", "03", { replaces: ["decision-a"] }),
    held("c", "04", { conflicts_with: ["decision-b"] }),
  ];
  for (const plan of [planOf(inARow, []), planOf(sample, []), planOf(MANY, MEETINGS)]) {
    const words = plan.lines.filter((one) => one.label);
    expect(words).toHaveLength(plan.lines.filter((one) => one.kind !== "join").length);
    for (const { kind, label } of words) {
      if (!label || kind === "join") continue;
      const half = roomOf(kind) / 2;
      const under = plan.nodes.filter(
        ({ x, y, width, height }) =>
          x < label.x + half && x + width > label.x - half && y < label.y + 10 && y + height > label.y - 10,
      );
      expect(under.map((one) => idOf(one.record))).toEqual([]);
    }
  }
});

test("a decision and what replaced it are in one row, with an arrow and its word between them", () => {
  const plan = planOf(MANY, MEETINGS);
  for (const [old, next] of [
    ["jwt", "sessions"],
    ["photos-disk", "photos-storage"],
  ]) {
    const [a, b] = [nodeOf(plan, old), nodeOf(plan, next)];
    expect(a.y + a.height / 2).toBeCloseTo(b.y + b.height / 2);
    const line = plan.lines.find((one) => one.id === `swap decision-${old} decision-${next}`);
    expect(line?.head).toBeTruthy();
    expect(line?.label).toBeTruthy();
  }
  expect(nodeOf(plan, "jwt").gone).toBe(true);
});

for (const [name, plan] of [
  ["the sample's decisions", planOf(sample, [])],
  ["thirty decisions", planOf(MANY, MEETINGS)],
] as const) {
  test(`with ${name}, nothing is over something else, and no line goes through a decision`, () => {
    for (const [i, a] of plan.nodes.entries()) {
      expect(a.x + a.width).toBeLessThanOrEqual(plan.width + 0.1);
      expect(a.y + a.height).toBeLessThanOrEqual(plan.height);
      for (const b of plan.nodes.slice(i + 1)) {
        const apart = a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
        expect(apart, `${idOf(a.record)} and ${idOf(b.record)}`).toBe(true);
      }
    }
    for (const line of plan.lines) {
      for (const { from, to } of piecesOf(line.path)) {
        for (const node of plan.nodes) {
          const [left, right] = [Math.min(from.x, to.x), Math.max(from.x, to.x)];
          const [top, bottom] = [Math.min(from.y, to.y), Math.max(from.y, to.y)];
          const inside =
            right > node.x + 1 &&
            left < node.x + node.width - 1 &&
            bottom > node.y + 1 &&
            top < node.y + node.height - 1;
          expect(inside, `${line.id} through ${idOf(node.record)}`).toBe(false);
        }
      }
    }
  });
}

test("decisions that depend on each other in a circle, or replace each other, still make a map", () => {
  const all = [
    made("a", { depends_on: ["decision-b"], replaces: ["decision-b"], replaced_by: "decision-b" }),
    made("b", { depends_on: ["decision-a"], replaces: ["decision-a"], replaced_by: "decision-a" }),
  ];
  expect(planOf(all, []).nodes).toHaveLength(2);
  expect(planOf([], []).nodes).toEqual([]);
});
