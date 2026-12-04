// The map as a drawing: a column for each meeting, a band for each area, and lines that never go through a decision.
// Every number is in the drawing's own units. A unit is always as large, so its words are as large as the page's, and
// the drawing is spread out over the room it has instead.

import type { DecisionId, DecisionRecord, Meeting } from "@buildberry/contracts";
import { day } from "@/lib/words";
import { areasOf, idOf, isGone, OTHER, oldestFirst, tiesOf } from "./decisions";

const GUTTER = 128; // the names of the areas
/** The dates of the meetings, with or without their names. */
const HEAD = { named: 58, dates: 38 };
const NARROWEST = 168;
const WIDEST = 288;
const GAP = 26;
const BETWEEN = 30; // rows of one area
const BETWEEN_BANDS = 46;
/** A drawing with little in it is spread out to this width, or to the room it has if that's more. */
export const SMALLEST = 900;
/** How large a unit is on the page, in rem. */
export const UNIT = 0.056;

export const FONT = 17.8;
const LEADING = 20.4;
const PADDING = 9;
const MOST_LINES = 4;
export const MOST_AREAS = 9;

export interface Node {
  record: DecisionRecord;
  column: number;
  x: number;
  y: number;
  width: number;
  height: number;
  gone: boolean;
}
export type LineKind = "join" | "swap" | "clash";
export interface Line {
  /** Its kind and the two decisions. It stays the same when they move. */
  id: string;
  ends: [DecisionId, DecisionId];
  kind: LineKind;
  path: string;
  /** The arrow on its end, if it has one. */
  head: string | null;
  /** The place of its word, if there's room for it. */
  label: { x: number; y: number } | null;
}
export interface Plan {
  width: number;
  height: number;
  /** The space at the top with the meetings in it. */
  head: number;
  meetings: { id: string; x: number; width: number; date: string; name: string }[];
  bands: { name: string; y: number; rule: number }[];
  nodes: Node[];
  lines: Line[];
}

interface Column {
  id: string;
  date: string;
  name: string;
}

/** One column for each meeting, in the order they were held. What was written by hand goes by its day. */
function columnsOf(records: DecisionRecord[], meetings: Meeting[]): { columns: Column[]; of: Map<DecisionId, number> } {
  const columns: Column[] = [];
  const of = new Map<DecisionId, number>();
  for (const record of records) {
    const { decided_at, meeting_id } = record.shared;
    const id = meeting_id ?? day(decided_at);
    let at = columns.findIndex((one) => one.id === id);
    if (at < 0) {
      const name = meetings.find((one) => one.id === meeting_id)?.title ?? "";
      at = columns.push({ id, date: day(decided_at), name }) - 1;
    }
    of.set(idOf(record), at);
  }
  return { columns, of };
}

/** About how wide a word is, in units. Too wide is better than too narrow, or a title would be cut. */
const widthOf = (word: string) =>
  [...word].reduce(
    (sum, letter) =>
      sum + (/[ilj.,’'|!]/.test(letter) ? 0.28 : /[mwMW@]/.test(letter) ? 0.86 : /[A-Z0-9]/.test(letter) ? 0.64 : 0.53),
    0,
  ) * FONT;
const SPACE = 0.25 * FONT;

/** What's written on a line. */
export const WORDS = { swap: "replaced by", clash: "conflict" } as const;
/** How much of the line is seen on each side of its word. */
const SEEN = 26;
/** How much space a word on a line takes, with what's free around it. */
export const roomOf = (kind: keyof typeof WORDS) => widthOf(WORDS[kind]) + 1.2 * FONT;

export function linesIn(title: string, width: number): number {
  let [lines, at] = [1, 0];
  for (const word of title.split(/\s+/).filter(Boolean)) {
    const long = widthOf(word);
    if (at > 0 && at + SPACE + long > width) {
      lines += 1;
      at = long;
    } else at += (at > 0 ? SPACE : 0) + long;
  }
  return lines;
}

interface Tied {
  kind: LineKind;
  from: DecisionId;
  to: DecisionId;
}

/** Every tie once, from the older decision to the newer one. */
function tiedIn(records: DecisionRecord[]): Tied[] {
  const order = new Map(records.map((one, i) => [idOf(one), i]));
  const found = new Map<string, Tied>();
  const KINDS = { "Replaced by": "swap", "Conflicts with": "clash", "Depends on": "join" } as const;
  for (const record of records) {
    for (const { word, to } of tiesOf(record, records)) {
      if (word === "Replaces" || word === "Needed by") continue;
      const kind = KINDS[word];
      for (const other of to) {
        const [a, b] = [idOf(record), idOf(other)];
        const turned = kind !== "swap" && (order.get(a) ?? 0) > (order.get(b) ?? 0);
        const [from, next] = turned ? [b, a] : [a, b];
        found.set(`${kind} ${from} ${next}`, { kind, from, to: next });
      }
    }
  }
  return [...found.values()];
}

/**
 * The rows of one area. Decisions that replace each other, or that conflict, stay in one row if they can, with nothing
 * between them, so the line between them is straight.
 */
function rowsOf(ids: DecisionId[], column: (id: DecisionId) => number, tied: Tied[]): Map<DecisionId, number> {
  const row = new Map<DecisionId, number>();
  const taken: [number, number][][] = [];
  for (const id of ids) {
    if (row.has(id)) continue;
    const together = [id];
    for (let last: DecisionId | undefined = id; last; ) {
      const from: DecisionId = last;
      last = (["swap", "clash"] as const)
        .flatMap((kind) => tied.filter((one) => one.kind === kind && one.from === from))
        .map((one) => one.to)
        .find((to) => ids.includes(to) && !row.has(to) && column(to) > column(from));
      if (last) together.push(last);
    }
    const [first, end] = [column(id), column(together[together.length - 1])];
    let free = taken.findIndex((spans) => spans.every(([a, b]) => end < a || first > b));
    if (free < 0) free = taken.push([]) - 1;
    taken[free].push([first, end]);
    for (const one of together) row.set(one, free);
  }
  return row;
}

export function planOf(records: DecisionRecord[], meetings: Meeting[], room = SMALLEST): Plan {
  const across = Math.max(SMALLEST, room);
  const ordered = [...records].sort(oldestFirst);
  const { columns, of: columnOf } = columnsOf(ordered, meetings);
  const column = (id: DecisionId) => columnOf.get(id) ?? 0;
  const tied = tiedIn(ordered);
  const areas = areasOf(ordered, MOST_AREAS);
  const names = [...new Set(ordered.map((one) => areas.get(idOf(one)) ?? OTHER))].sort(
    (a, b) => Number(a === OTHER) - Number(b === OTHER),
  );

  // ---- which row everything is in, counted from the top of the drawing
  const row = new Map<DecisionId, number>();
  const firstRow: number[] = [];
  let rows = 0;
  for (const name of names) {
    const ids = ordered.map(idOf).filter((id) => areas.get(id) === name);
    const own = rowsOf(ids, column, tied);
    firstRow.push(rows);
    for (const [id, at] of own) row.set(id, rows + at);
    rows += Math.max(...own.values()) + 1;
  }
  const rowAt = (id: DecisionId) => row.get(id) ?? 0;
  const inRow = (at: number) => ordered.map(idOf).filter((id) => rowAt(id) === at);
  const isStraight = ({ from, to }: Tied) =>
    rowAt(from) === rowAt(to) &&
    column(from) < column(to) &&
    !inRow(rowAt(from)).some((id) => column(id) > column(from) && column(id) < column(to));

  // ---- how wide everything is
  const gaps: number[] = columns.map((_, i) =>
    Math.max(
      GAP,
      ...tied
        .filter((one) => isStraight(one) && column(one.from) === i && column(one.to) === i + 1)
        .map((one) => (one.kind === "join" ? 0 : roomOf(one.kind) + 2 * SEEN)),
    ),
  );
  gaps[gaps.length - 1] = 0;
  const around = GUTTER + gaps.reduce((sum, gap) => sum + gap, 0);
  const width = Math.min(WIDEST, Math.max(NARROWEST, (across - around) / columns.length));
  const left = columns.map((_, i) => GUTTER + gaps.slice(0, i).reduce((sum, gap) => sum + gap, 0) + i * width);

  // ---- how high everything is
  const heightOf = (one: DecisionRecord) =>
    Math.max(50, Math.min(MOST_LINES, linesIn(one.shared.title, width - FONT)) * LEADING + PADDING);
  const heights = Array.from({ length: rows }, (_, at) =>
    Math.max(...ordered.filter((one) => rowAt(idOf(one)) === at).map(heightOf)),
  );
  const top: number[] = [];
  const headed = columns.some((one) => one.name) ? HEAD.named : HEAD.dates;
  let y = headed;
  for (let at = 0; at < rows; at++) {
    y += at === 0 ? 14 : firstRow.includes(at) ? BETWEEN_BANDS : BETWEEN;
    top.push(y);
    y += heights[at];
  }
  const height = y + BETWEEN;

  const nodes = ordered.map((record): Node => {
    const [at, tall] = [rowAt(idOf(record)), heightOf(record)];
    const place = column(idOf(record));
    return {
      record,
      column: place,
      x: left[place],
      y: top[at] + (heights[at] - tall) / 2,
      width,
      height: tall,
      gone: isGone(record),
    };
  });

  return {
    width: Math.max(across, around + columns.length * width),
    height,
    head: headed,
    meetings: columns.map((one, i) => ({ ...one, x: left[i], width: width + gaps[i] })),
    bands: names.map((name, i) => ({
      name,
      y: top[firstRow[i]],
      rule: i === 0 ? headed : top[firstRow[i]] - 14,
    })),
    nodes,
    lines: draw(tied, nodes, { left, top, heights, rowAt, isStraight }),
  };
}

interface Grid {
  left: number[];
  top: number[];
  heights: number[];
  rowAt: (id: DecisionId) => number;
  isStraight: (tied: Tied) => boolean;
}

const STEP = 5;
/** Where lines go up or down beside a column, counted from its left side. An arrow that ends there has room too. */
const BESIDE = [-19, -23, -16];
/** Where a line leaves and reaches a decision, counted from its left side. Each kind has its own place. */
const AT: Record<LineKind, number> = { join: 24, swap: 42, clash: 60 };
const ARROW = 9;

/**
 * A line goes straight when there's nothing between. Otherwise it goes along the free space between two rows, and up or
 * down beside a column. Lines that share such a space and come from different decisions are beside each other.
 */
function draw(tied: Tied[], nodes: Node[], { left, top, heights, rowAt, isStraight }: Grid): Line[] {
  const nodeOf = new Map(nodes.map((one) => [idOf(one.record), one]));
  const spaces = new Map<number, string[]>();
  const besides = new Map<number, string[]>();
  const turns = tied.map((one) => {
    if (isStraight(one)) return null;
    const [a, b] = [rowAt(one.from), rowAt(one.to)];
    // The space above row 3 is space 3.
    const [out, into] = b > a ? [a + 1, b] : b < a ? [a, b + 1] : [a + 1, a + 1];
    const name = `${one.kind} ${one.from}`;
    for (const space of [out, into]) {
      const there = spaces.get(space) ?? [];
      if (!there.includes(name)) there.push(name);
      spaces.set(space, there);
    }
    const column = nodeOf.get(one.to)?.column ?? 0;
    const there = besides.get(column) ?? [];
    if (out !== into && !there.includes(name)) there.push(name);
    besides.set(column, there);
    return { out, into, name, down: b > a, level: a === b };
  });
  const middle = (space: number, name: string) => {
    const there = spaces.get(space) ?? [];
    const above = space === 0 ? top[0] - 14 : top[space - 1] + heights[space - 1];
    const below = space === top.length ? above + BETWEEN : top[space];
    const step = Math.min(STEP, (below - above - 12) / Math.max(1, there.length));
    return (above + below) / 2 + (there.indexOf(name) - (there.length - 1) / 2) * step;
  };

  return tied.flatMap((one, i): Line[] => {
    const [from, to, turn] = [nodeOf.get(one.from), nodeOf.get(one.to), turns[i]];
    if (!from || !to) return [];
    const swap = one.kind === "swap";
    const ends: Line["ends"] = [one.from, one.to];
    const line = { id: `${one.kind} ${one.from} ${one.to}`, ends, kind: one.kind, head: null };
    if (!turn) {
      const [x, end, y] = [from.x + from.width, to.x, from.y + from.height / 2];
      const label = one.kind !== "join" ? { x: (x + end) / 2, y } : null;
      if (!swap) return [{ ...line, path: path([x, y], [end, y]), label }];
      return [{ ...line, path: path([x + 4, y], [end - 5, y]), head: head([end - 5, y], "right"), label }];
    }
    const [x, end] = [from.x + AT[one.kind], to.x + AT[one.kind]];
    const start = turn.down || turn.level ? from.y + from.height : from.y;
    const stop = turn.down ? to.y : to.y + to.height;
    const [first, last] = [middle(turn.out, turn.name), middle(turn.into, turn.name)];
    const short = swap ? (turn.down ? -5 : 5) : 0;
    const beside = left[to.column] + BESIDE[(besides.get(to.column) ?? []).indexOf(turn.name) % BESIDE.length];
    const points: [Point, ...Point[]] =
      turn.out === turn.into
        ? [
            [x, start],
            [x, first],
            [end, first],
            [end, stop + short],
          ]
        : [
            [x, start],
            [x, first],
            [beside, first],
            [beside, last],
            [end, last],
            [end, stop + short],
          ];
    const along = turn.out === turn.into ? end : beside;
    const label = one.kind !== "join" && Math.abs(along - x) > 130 ? { x: (x + along) / 2, y: first } : null;
    const arrow = swap ? head([end, stop + short], turn.down ? "down" : "up") : null;
    return [{ ...line, path: path(...points), head: arrow, label }];
  });
}

type Point = [number, number];
const round = (value: number) => Math.round(value * 10) / 10;

/** From one point to the next, without the ones that change nothing. */
function path(first: Point, ...rest: Point[]): string {
  let [x, y] = first.map(round);
  let drawn = `M${x} ${y}`;
  for (const [nextX, nextY] of rest.map((point) => point.map(round))) {
    if (nextX !== x) drawn += `H${nextX}`;
    if (nextY !== y) drawn += `V${nextY}`;
    [x, y] = [nextX, nextY];
  }
  return drawn;
}

function head([x, y]: Point, to: "right" | "down" | "up"): string {
  const [a, b, c] = {
    right: [
      [x - ARROW, y - ARROW],
      [x, y],
      [x - ARROW, y + ARROW],
    ],
    down: [
      [x - ARROW, y - ARROW],
      [x, y],
      [x + ARROW, y - ARROW],
    ],
    up: [
      [x - ARROW, y + ARROW],
      [x, y],
      [x + ARROW, y + ARROW],
    ],
  }[to].map((point) => point.map(round).join(" "));
  return `M${a}L${b}L${c}`;
}
