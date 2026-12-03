// The agent's mark while it listens, thinks and speaks. It's one drawing: a body and five parts in it, which are bars or
// dots. Each state is a pose of them, and the mark flows from the one it's in to the next.

import { type RefObject, useEffect, useId, useLayoutEffect, useRef } from "react";
import { isOn, type Live } from "@/lib/live";
import { calm, fade } from "@/lib/motion";
import { useSound } from "@/lib/use-sound";
import type { Face } from "./scene";

export type Doing = Extract<Face, "listening" | "thinking" | "speaking">;
export const isDoing = (face: Face): face is Doing => ["listening", "thinking", "speaking"].includes(face);

/** Sizes are in parts of the drawing, which is this high. */
const HIGH = 96;
const MIDDLE = HIGH / 2;

interface Part {
  x: number;
  y: number;
  wide: number;
  high: number;
}
interface Pose {
  body: { wide: number; high: number; round: number };
  /** How thick the body's edge is. Listening is a ring, and speaking is filled beyond the middle, so it closes early. */
  edge: number;
  /** How much further away the text beside it stands. */
  apart: number;
  /** How far the rings around the body reach. */
  around: number;
  parts: Part[];
}

/** What a pose is drawn from. */
export interface Now {
  /** How loud it is, from the middle to the edges. */
  loud: number[];
  /** How strong its voice is. */
  voice: number;
  /** Seconds that the mark has been there, and that it has been thinking. */
  at: number;
  thought: number;
  /** Which bar each part is, from the left. */
  bars: number[];
}
const IN_ORDER = [0, 1, 2, 3, 4];
/** A still picture of each state, for whoever wants less motion. */
export const STILL: Now = { loud: [0.65, 0.6, 0.5], voice: 0.6, at: 0.35, thought: 0.2, bars: IN_ORDER };

const LISTENING = [0.42, 0.74, 1, 0.74, 0.42];
const SPEAKING = [0.5, 0.8, 1, 0.8, 0.5];
/** Where on the ring each bar goes first, in fifths from the top, so that none crosses another. */
const FIRST = [4, 3, 0, 2, 1];
const FIFTH = (2 * Math.PI) / 5;

export const POSES: Record<Doing, (now: Now) => Pose> = {
  listening: ({ loud, at, bars }) => ({
    body: { wide: HIGH, high: HIGH, round: MIDDLE },
    edge: 7,
    apart: 0,
    around: 0,
    parts: bars.map((bar) => {
      const out = Math.abs(bar - 2);
      const high = 9 + 54 * (LISTENING[bar] ?? 0) * (loud[out] ?? 0) + 2 * Math.sin(at * 1.6 - out * 0.9);
      return { x: (bar - 2) * 12.5, y: 0, wide: 7, high };
    }),
  }),
  // The ring is gone, and five balls go round in its place. Each swells when the beat reaches it.
  thinking: ({ thought }) => ({
    body: { wide: HIGH, high: HIGH, round: MIDDLE },
    edge: 0,
    apart: 0,
    around: 0,
    parts: FIRST.map((fifth) => {
      const angle = fifth * FIFTH - Math.PI / 2 + thought * 2.2;
      const size = 18 + 6 * Math.cos(fifth * FIFTH - thought * 3.4);
      return { x: 35 * Math.cos(angle), y: 35 * Math.sin(angle), wide: size, high: size };
    }),
  }),
  speaking: ({ voice, at, bars }) => ({
    body: { wide: 176, high: HIGH, round: MIDDLE },
    edge: 1.5 * MIDDLE,
    apart: 12,
    around: 5 + 9 * voice,
    parts: bars.map((bar) => {
      const own = 0.72 + 0.28 * Math.sin(at * (9 + bar * 1.7) + bar * 2.1);
      return { x: (bar - 2) * 25, y: 0, wide: 13, high: 14 + 62 * (SPEAKING[bar] ?? 0) * (0.3 + 0.7 * voice) * own };
    }),
  }),
};

type Share = Record<Doing, number>;
const only = (doing: Doing): Share => ({ listening: 0, thinking: 0, speaking: 0, [doing]: 1 });
const DOINGS: Doing[] = ["listening", "thinking", "speaking"];

/** A bit of each pose, so any of them can turn into any other at any time. */
export function mix(share: Share, now: Now): Pose {
  const poses = DOINGS.map((doing) => ({ pose: POSES[doing](now), much: share[doing] }));
  const sum = (read: (pose: Pose) => number) => poses.reduce((all, { pose, much }) => all + much * read(pose), 0);
  const part = (i: number, what: keyof Part) => sum((pose) => pose.parts[i]?.[what] ?? 0);
  return {
    body: { wide: sum((p) => p.body.wide), high: sum((p) => p.body.high), round: sum((p) => p.body.round) },
    edge: sum((pose) => pose.edge),
    apart: sum((pose) => pose.apart),
    around: sum((pose) => pose.around),
    parts: IN_ORDER.map((i) => ({ x: part(i, "x"), y: part(i, "y"), wide: part(i, "wide"), high: part(i, "high") })),
  };
}

/** Which bar each ball becomes: the one that's as far from the left as it is. */
function fromTheLeft(balls: Part[]): number[] {
  const order = [...IN_ORDER].sort((a, b) => (balls[a]?.x ?? 0) - (balls[b]?.x ?? 0));
  return IN_ORDER.map((ball) => order.indexOf(ball));
}

function draw(svg: SVGSVGElement, beside: HTMLElement | null, share: Share, now: Now) {
  const { body, edge, apart, around, parts } = mix(share, now);
  // The body grows to the right, so its left edge stays in line with everything under it.
  const centre = Math.max(body.wide, HIGH) / 2;
  const [far, near, whole, ...rest] = svg.querySelectorAll("rect");
  const [hole, window] = rest.splice(parts.length, 2);
  const box = (rect: SVGRectElement | undefined, wide: number, high: number, round: number, x = 0, y = 0) => {
    const all = { x: centre + x - wide / 2, y: MIDDLE + y - high / 2, width: wide, height: high, rx: round };
    for (const [name, value] of Object.entries(all)) rect?.setAttribute(name, value.toFixed(2));
  };
  box(far, body.wide + 2 * around, body.high + 2 * around, body.round + around);
  box(near, body.wide + around, body.high + around, body.round + around / 2);
  box(whole, body.wide, body.high, body.round);
  // A little more than what's inside the edge, so that without an edge nothing of the body is left.
  const cut = edge - 1;
  for (const one of [hole, window]) {
    const high = Math.max(body.high - 2 * cut, 0);
    box(one, high && Math.max(body.wide - 2 * cut, 0), high, Math.max(body.round - cut, 0));
  }
  rest.forEach((bar, i) => {
    const part = parts[i % parts.length];
    if (part) box(bar, part.wide, part.high, Math.min(part.wide, part.high) / 2, part.x, part.y);
  });
  const room = (2 * centre - HIGH + apart) / HIGH;
  if (beside) beside.style.transform = `translateX(calc(var(--mark) * ${room.toFixed(4)}))`;
}

/** How fast it goes to the next pose, and how fast it follows a sound that gets louder or softer, in milliseconds. */
const FLOW = 110;
const LOUDER = 45;
const SOFTER = 190;
/** A bar follows what was heard this many frames ago, so a sound runs from the middle to the edges. */
const LATER = 4;

const follow = (value: number, to: number, ms: number, pace: number) =>
  value + (to - value) * (1 - Math.exp(-ms / pace));

interface Props {
  doing: Doing;
  live: Live;
  /** What stands beside it, and makes room when it grows. */
  beside: RefObject<HTMLElement | null>;
}

export function Mark({ doing, live, beside }: Props) {
  const { sound, table } = useSound();
  const svg = useRef<SVGSVGElement>(null);
  const open = useId();
  const own = sound.state === "open";
  const heard = live.health?.sound;
  const level = isOn(live) && heard?.state === "connected" ? heard.level : 0;
  const said = live.answers.at(-1)?.said.length ?? 0;
  // What the next frame looks at.
  const here = useRef({ doing, level: () => level, said });
  here.current = { doing, level: own ? table.level : () => level, said };

  useLayoutEffect(() => {
    const mark = svg.current;
    if (!mark) return;
    const share = only(here.current.doing);
    const still = calm();
    const now: Now = { ...STILL, loud: [0, 0, 0] };
    draw(mark, beside.current, share, still ? STILL : now);
    let frame = 0;
    if (!still) {
      let before = performance.now();
      let soft = 0;
      let spoken = here.current.said;
      let pulse = 1;
      let last = here.current.doing;
      const past: number[] = [];
      const next = (at: number) => {
        // A page that was in the background goes on where it was.
        const ms = Math.min(Math.max(at - before, 0), 64);
        before = at;
        const { doing, level, said } = here.current;
        if (doing !== last) {
          if (doing === "thinking" && share.thinking < 0.02) Object.assign(now, { thought: 0, bars: IN_ORDER });
          if (last === "thinking" && share.thinking > 0.9) now.bars = fromTheLeft(POSES.thinking(now).parts);
          if (doing === "speaking") pulse = 1;
          last = doing;
        }
        for (const one of DOINGS) share[one] = follow(share[one], one === doing ? 1 : 0, ms, FLOW);

        const loud = level();
        soft = follow(soft, loud, ms, loud > soft ? LOUDER : SOFTER);
        past.unshift(soft);
        past.length = Math.min(past.length, 2 * LATER + 1);
        now.loud = [0, 1, 2].map((out) => past[out * LATER] ?? 0);

        // Each word that's heard is a beat, and in a pause it calms down.
        if (said !== spoken) pulse = 1;
        spoken = said;
        pulse = follow(pulse, 0.25, ms, 420);
        now.voice = follow(now.voice, pulse, ms, 70);
        now.at += ms / 1000;
        now.thought += ms / 1000;
        draw(mark, beside.current, share, now);
        frame = requestAnimationFrame(next);
      };
      frame = requestAnimationFrame(next);
    }
    return () => {
      cancelAnimationFrame(frame);
      if (beside.current) beside.current.style.transform = "";
    };
  }, [beside]);

  const shown = useRef(doing);
  useEffect(() => {
    const other = shown.current !== doing;
    shown.current = doing;
    if (!svg.current || !calm()) return;
    draw(svg.current, beside.current, only(doing), STILL);
    if (other) fade(svg.current);
  }, [doing, beside]);

  return (
    <svg ref={svg} className={`face moving ${doing}`} viewBox={`0 0 ${HIGH} ${HIGH}`} aria-hidden="true">
      <rect className="around" />
      <rect className="around" />
      <rect className="body" />
      <g className="on">
        {IN_ORDER.map((part) => (
          <rect key={part} />
        ))}
      </g>
      <rect className="hole" />
      <clipPath id={open}>
        <rect />
      </clipPath>
      {/* The parts again, as they look where the body is open. */}
      <g clipPath={`url(#${open})`}>
        {IN_ORDER.map((part) => (
          <rect key={part} />
        ))}
      </g>
    </svg>
  );
}
