import { Component, createRef, type ReactNode } from "react";
import * as motion from "@/lib/motion";
import { type Shot, STEPS } from "./story";

const CARRY = "cubic-bezier(.32, .72, 0, 1)";

interface Was {
  box: DOMRect;
  font: number;
  block: boolean;
}
interface WasWord extends Was {
  text: string;
}
interface Before {
  board: motion.Before;
  fly: Map<string, Was>;
  title: WasWord[];
  button: HTMLElement | null;
  picture: Element | null;
}

const look = (el: Element, block = false): Was => ({
  block,
  box: el.getBoundingClientRect(),
  font: Number.parseFloat(getComputedStyle(el).fontSize),
});

function carry(el: Element | null, was: Was | undefined, delay = 0, ms = 520) {
  if (!el || !was) return;
  const to = el.getBoundingClientRect();
  if (!to.width || !was.box.width) return;
  const size = was.font / Number.parseFloat(getComputedStyle(el).fontSize);
  const [x, y] = was.block ? [was.box.width / to.width, was.box.height / to.height] : [size, size];
  const start = `translate(${was.box.left - to.left}px, ${was.box.top - to.top}px) scale(${x}, ${y})`;
  const frames = [
    { transformOrigin: "0 0", transform: start },
    { transformOrigin: "0 0", transform: "none" },
  ];
  motion.run(el, frames, ms, CARRY, delay);
}

const plain = (word: string) => word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "") || word;

const wordsIn = (el: Element | null): WasWord[] =>
  el ? motion.all(el, "[data-w]").map((word) => ({ ...look(word), text: word.textContent ?? "" })) : [];

function carryWords(el: Element | null, was: WasWord[], delay = 0, ms = 520) {
  if (!el || was.length === 0) return;
  const left = [...was];
  for (const word of motion.all(el, "[data-w]")) {
    const i = left.findIndex((old) => plain(old.text) === plain(word.textContent ?? ""));
    if (i < 0) motion.fade(word, 200, delay + ms / 2);
    else carry(word, left.splice(i, 1)[0], delay, ms);
  }
}

function copyOf(el: HTMLElement | null) {
  if (!el) return null;
  const box = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  const copy = el.cloneNode(true) as HTMLElement;
  copy.setAttribute("aria-hidden", "true");
  Object.assign(copy.style, {
    position: "fixed",
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    height: `${box.height}px`,
    margin: "0",
    font: style.font,
    color: style.color,
    background: style.background,
    borderRadius: style.borderRadius,
    pointerEvents: "none",
    zIndex: "3",
  });
  return copy;
}

const PRESS = 300;

function press(root: HTMLElement, button: HTMLElement | null) {
  if (!button) return;
  document.body.append(button);
  const gone = () => button.remove();
  button
    .animate(
      [
        { transform: "none", opacity: 1 },
        { transform: "scale(.96)", opacity: 1, offset: 0.35 },
        { transform: "scale(.96)", opacity: 1, offset: 0.7 },
        { transform: "scale(.96)", opacity: 0 },
      ],
      { duration: PRESS, fill: "forwards" },
    )
    .finished.then(gone, gone);
  for (const el of motion.all(root, ".slot > :not(.bg)"))
    motion.run(el, [{ opacity: 0 }, { opacity: 1 }], 220, "linear", PRESS - 40);
}

function hideSaid(root: HTMLElement) {
  const said = motion.all(root, ".talk dd span");
  for (const word of motion.all(root, ".point h1 [data-w]")) {
    const text = plain(word.textContent ?? "");
    const there = text.length > 2 ? said.findIndex((one) => plain(one.textContent ?? "") === text) : -1;
    const source = there >= 0 ? said.splice(there, 1)[0] : null;
    if (source) motion.run(source, [{ opacity: 0 }, { opacity: 0, offset: 0.8 }, { opacity: 1 }], 700, "linear");
  }
}

function arriveAtStart(root: HTMLElement, old: Element | null) {
  const go = motion.one(root, ".go");
  if (!go) return;
  const [from, to] = [root.getBoundingClientRect(), go.getBoundingClientRect()];
  if (old instanceof HTMLElement && from.width && to.width) {
    const size = to.width / from.width;
    const x = to.left + to.width / 2 - from.left - (from.width * size) / 2;
    const y = to.top + to.height / 2 - from.top - (from.height * size) / 2;
    old.style.pointerEvents = "none";
    root.append(old);
    const gone = () => old.remove();
    old
      .animate(
        [
          { transformOrigin: "0 0", transform: "none", opacity: 1 },
          { opacity: 1, offset: 0.35 },
          { transformOrigin: "0 0", transform: `translate(${x}px, ${y}px) scale(${size})`, opacity: 0 },
        ],
        { duration: 480, easing: CARRY, fill: "forwards" },
      )
      .finished.then(gone, gone);
  }
  motion.run(
    go,
    [
      { opacity: 0, transform: "scale(.92)" },
      { opacity: 1, transform: "none" },
    ],
    280,
    CARRY,
    260,
  );
}

interface Props {
  step: number;
  children: ReactNode;
}

export class Moves extends Component<Props> {
  private readonly root = createRef<HTMLDivElement>();

  override getSnapshotBeforeUpdate(old: Props): Before | null {
    const root = this.root.current;
    if (old.step === this.props.step || !root) return null;
    return {
      board: motion.before(root),
      fly: new Map(
        motion.all(root, "[data-fly]").map((el) => [el.dataset.fly ?? "", look(el, el.dataset.fly === "frame")]),
      ),
      title: wordsIn(motion.one(root, "[data-title]")),
      button: copyOf(motion.one(root, ".slot .set > :first-child")),
      picture:
        STEPS[this.props.step]?.shot.view === "start" ? (root.firstElementChild?.cloneNode(true) as Element) : null,
    };
  }

  override componentDidUpdate(old: Props, _: unknown, was: Before | null) {
    const root = this.root.current;
    if (was && root && !motion.calm()) play(root, old.step, this.props.step, was);
  }

  override render() {
    return (
      <div className="moves" ref={this.root}>
        {this.props.children}
      </div>
    );
  }
}

function play(root: HTMLElement, from: number, to: number, was: Before) {
  const [a, b] = [STEPS[from], STEPS[to]];
  if (!a || !b) return;
  if (Math.abs(to - from) > 1) return;
  const forward = to > from;
  const [old, next] = [a.shot, b.shot];
  if (forward && next.view === "start") return arriveAtStart(root, was.picture);

  for (const el of motion.all(root, "[data-fly]")) {
    const name = el.dataset.fly ?? "";
    if (name === "talk" && old.view === next.view) continue;
    carry(el, was.fly.get(name), 0, name === "frame" ? 520 : 560);
  }
  carryWords(motion.one(root, "[data-title]"), was.title, 60);

  if (old.view !== next.view) {
    if (next.view === "board") {
      motion.rise(motion.all(root, ".agent, .point, .slot, .rec header, .rows li"), 0, 20);
    }
    if (next.view === "pull-request") {
      motion.rise(motion.all(root, ".decision-card > :not([data-title]), .pr-part, .comment > *, .merge"), 120, 40);
    }
    return;
  }
  if (next.view === "pull-request") {
    motion.rise(motion.all(root, ".comment > *, .merge"), 0, 45);
    const lit = motion.one(root, ".against > .bg");
    if (lit) {
      const grow = [
        { transformOrigin: "100% 0", transform: "scaleX(0)" },
        { transformOrigin: "100% 0", transform: "none" },
      ];
      motion.run(lit, grow, 220);
    }
    return;
  }
  if (next.view === "board") board(root, old, next, was, forward);
}

const slotKey = (shot: Shot) => (shot.slot ? `${shot.slot.kind} ${JSON.stringify(shot.slot)}` : "");

function board(root: HTMLElement, from: Shot, to: Shot, was: Before, forward: boolean) {
  if (from.agent !== to.agent) motion.agent(root, was.board, { face: true, under: false });

  if (from.meeting.title !== to.meeting.title) {
    motion.turnPage(root);
    motion.rise([motion.one(root, ".rec h2")]);
  } else {
    const before = new Map(from.rows.map((row) => [row.number, JSON.stringify(row.title)]));
    const changed = to.rows.filter((row) => before.get(row.number) !== JSON.stringify(row.title));
    motion.land(
      changed.map((row) => motion.one(root, `.rows [data-place="${row.number}"]`)).filter((el) => el !== null),
    );
  }

  const samePoint = from.point.id === to.point.id;
  const answered = forward && from.slot?.kind === "question" && to.slot?.kind === "settled";
  if (answered) {
    motion.settled(root, motion.one(root, '.rows [data-place="1"]'), was.board);
    motion.keep(root, was.board);
    press(root, was.button);
    return;
  }
  if (samePoint) motion.keep(root, was.board);
  else if (forward) {
    motion.heard(root, was.board);
    hideSaid(root);
  } else motion.rise(motion.all(root, ".point > *"), 0, 30);

  if (slotKey(from) === slotKey(to)) return;
  if (!forward) return to.slot ? motion.ask(root, 0) : undefined;
  if (!to.slot) return motion.quiet(root, was.board);
  if (from.slot) motion.quiet(root, was.board);
  if (to.slot.kind === "hand") return motion.hand(root);
  if (to.slot.kind === "answer") {
    motion.speak(root, was.board);
    return press(root, was.button);
  }
  motion.ask(root, samePoint ? 0 : 420);
}
