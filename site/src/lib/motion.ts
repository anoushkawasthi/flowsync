// How things move. It works on the elements on the page, so it doesn't matter what drew them. Only transform and
// opacity are animated, and on the map its lines and the colour of the decision that's picked. The rules behind the
// numbers are in design/look/ux.md, under "Motion".

/** One thing going to a new place. */
const CARRY = "cubic-bezier(.32, .72, 0, 1)";
/** Something new appearing. */
const ARRIVE = "cubic-bezier(.2, .8, .2, 1)";
/** Something going away. */
const LEAVE = "cubic-bezier(.4, 0, 1, 1)";
const MS = { leave: 140, arrive: 280, carry: 520 };
/** Long enough to be seen after the page has come. */
const POINT_OUT_MS = 3_200;

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

type Root = ParentNode;
export const one = (root: Root, what: string) => root.querySelector<HTMLElement>(what);
export const all = (root: Root, what: string) => [...root.querySelectorAll<HTMLElement>(what)];

/** Where something was, and how large. A block changes its shape on the way, and text keeps it. */
interface Was {
  box: DOMRect;
  font: number;
  block: boolean;
}
interface WasWord extends Was {
  text: string;
}
/** A picture of something that's about to go, to fade out on top of the page. */
interface Picture extends Was {
  copy: HTMLElement;
}

let running: Animation[] = [];

export function run(el: Element | null, frames: Keyframe[], ms: number, ease = ARRIVE, delay = 0) {
  if (!el) return;
  const still = calm();
  const move = still
    ? el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, easing: "linear", fill: "backwards" })
    : el.animate(frames, { duration: ms, easing: ease, delay, fill: "backwards" });
  running.push(move);
  const done = () => {
    running = running.filter((other) => other !== move);
  };
  move.finished.then(done, done);
}

/** A new move never waits for an old one: the old one jumps to its end. */
export function settle() {
  for (const move of running) move.finish();
  running = [];
}

const from = (by: number): Keyframe[] => [
  { opacity: 0, transform: `translateY(${by}px)` },
  { opacity: 1, transform: "none" },
];
const FADE: Keyframe[] = [{ opacity: 0 }, { opacity: 1 }];

/** New things come up a few pixels, one shortly after the other. */
export function rise(els: (Element | null)[], delay = 0, gap = 30, by = 12) {
  const there = els.filter((el) => el !== null);
  there.forEach((el, i) => {
    run(el, from(by), MS.arrive, ARRIVE, delay + Math.min(i, 8) * gap);
  });
}

export const fade = (el: Element | null, ms = 200, delay = 0) => run(el, FADE, ms, "linear", delay);

const look = (el: Element | null, block = false): Was | null =>
  el && { block, box: el.getBoundingClientRect(), font: Number.parseFloat(getComputedStyle(el).fontSize) };

/** Bring something to its own place from an old one. */
function carry(el: Element | null, was: Was | null | undefined, delay = 0, ms = MS.carry) {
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
  run(el, frames, ms, CARRY, delay);
}

/** The same word, whatever comma follows it. */
const plain = (word: string) => word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "") || word;

const wordsIn = (el: Element | null): WasWord[] =>
  el ? all(el, "[data-w]").map((word) => ({ ...(look(word) as Was), text: word.textContent ?? "" })) : [];

/** A title travels word by word, so it can break into different lines on the way. */
function carryWords(el: Element | null, was: WasWord[], delay = 0, ms = MS.carry) {
  if (!el || was.length === 0) return;
  const left = [...was];
  for (const word of all(el, "[data-w]")) {
    const i = left.findIndex((old) => plain(old.text) === plain(word.textContent ?? ""));
    if (i < 0) fade(word, 200, delay + ms / 2);
    else carry(word, left.splice(i, 1)[0], delay, ms);
  }
}

/** Remember how something looks, because its styles are gone once it's off the page. */
function picture(el: HTMLElement | null, block = false): Picture | null {
  if (!el || calm()) return null;
  const was = look(el, block) as Was;
  const style = getComputedStyle(el);
  const copy = el.cloneNode(true) as HTMLElement;
  copy.removeAttribute("id");
  copy.setAttribute("aria-hidden", "true");
  copy.dataset.ghost = "";
  Object.assign(copy.style, {
    position: "fixed",
    left: `${was.box.left}px`,
    top: `${was.box.top}px`,
    width: `${was.box.width}px`,
    height: `${was.box.height}px`,
    margin: "0",
    font: style.font,
    letterSpacing: style.letterSpacing,
    color: style.color,
    background: style.background,
    borderRadius: style.borderRadius,
    textWrap: "balance",
    pointerEvents: "none",
    zIndex: "3",
  });
  return { ...was, copy };
}

/** The old thing fades out where it was, or on its way to a new place, while the new one takes over. */
function ghost(old: Picture | null, to?: DOMRect) {
  if (!old) return;
  const { copy, box } = old;
  document.body.append(copy);
  const gone = () => copy.remove();
  const going: Keyframe[] = to
    ? [
        { transformOrigin: "0 0", transform: "none", opacity: 1 },
        { opacity: 1, offset: 0.7 },
        {
          transformOrigin: "0 0",
          transform: `translate(${to.left - box.left}px, ${to.top - box.top}px) scale(${to.width / box.width}, ${to.height / box.height})`,
          opacity: 0,
        },
      ]
    : [{ opacity: 1 }, { opacity: 0 }];
  copy
    .animate(going, { duration: to ? 420 : MS.leave, easing: to ? CARRY : LEAVE, fill: "forwards" })
    .finished.then(gone, gone);
}

// ---- the board

/** Where everything on the board was, just before it changed. */
export interface Before {
  title: Picture | null;
  number: Picture | null;
  word: Picture | null;
  face: Picture | null;
  slot: Picture | null;
  choice: Picture | null;
  under: Was | null;
  side: Was | null;
  titleWords: WasWord[];
  /** The words of every title by its card, wherever it was on the left. */
  cards: Map<string, WasWord[]>;
  /** The title that goes along when a decision is opened, or left again. */
  theTitle: WasWord[];
  /** The block of colour of the decision that's picked on the map. */
  picked: Was | null;
  /** Everything on the map or the list that keeps its name when it gets another place. */
  places: Map<string, Was>;
  /** The map's lines, as they were drawn. */
  lines: Set<string>;
}

const lineOf = (line: Element) => `${line.getAttribute("data-line")} ${line.getAttribute("d")}`;

export function before(root: Root): Before {
  settle();
  const cards = all(root, ".point [data-card]").map((el) => [el.dataset.card ?? "", wordsIn(el)] as const);
  return {
    title: picture(one(root, ".point h1")),
    number: picture(one(root, ".point .n")),
    word: picture(one(root, ".agent .state")),
    face: picture(one(root, ".agent .face")),
    slot: picture(one(root, ".slot > .bg"), true),
    choice: picture(one(root, ".slot h2, .slot .speech")),
    under: look(one(root, ".places .under"), true),
    side: look(one(root, ".side > .bg"), true),
    titleWords: wordsIn(one(root, ".point h1")),
    cards: new Map(cards),
    theTitle: wordsIn(one(root, ".the-title")),
    picked: look(one(root, ".node.picked > .bg"), true),
    places: new Map(all(root, "[data-at]").map((el) => [el.dataset.at ?? "", look(el) as Was])),
    lines: new Set(all(root, "[data-line]").map(lineOf)),
  };
}

/** Words that were said leave the talk and become the title. Words nobody said come up between them. */
export function heard(root: Root, was: Before) {
  const title = one(root, ".point h1");
  const before = was.cards.get(title?.dataset.card ?? "");
  ghost(was.number);
  if (before?.length) {
    carryWords(title, before);
  } else {
    ghost(was.title);
    const said = all(root, ".talk dd span");
    all(root, ".point h1 [data-w]").forEach((word, i) => {
      const text = plain(word.textContent ?? "");
      const there = text.length > 2 ? said.findIndex((one) => plain(one.textContent ?? "") === text) : -1;
      if (there >= 0) carry(word, look(said.splice(there, 1)[0]), i * 25, 560);
      else run(word, from(16), MS.arrive, ARRIVE, 120 + i * 25);
    });
  }
  rise([one(root, ".point .n"), ...all(root, ".point > :not(h1):not(.n)")], 160);
}

/** The same title stays, at another size or in another place. */
export function keep(root: Root, was: Before) {
  carryWords(one(root, ".point h1"), was.titleWords, 0, 420);
  const [number, old] = [one(root, ".point .n"), was.number];
  if (number && old) carry(number, old, 0, 420);
}

/** The block of colour comes up, and what's asked in it. */
export function ask(root: Root, delay: number) {
  run(one(root, ".slot > .bg"), from(28), 360, ARRIVE, delay);
  rise(all(root, ".slot > :not(.bg), .slot .set > *"), delay + 60, 25);
}

/** The block of colour becomes the tag, and the words land in the place they keep. */
export function settled(root: Root, row: Element | null, was: Before) {
  if (row) {
    carry(one(row, ".tag > .bg"), was.slot);
    carryWords(one(row, ".t"), was.titleWords);
    fade(one(row, ".tag b"), 160, 260);
  }
  ghost(was.slot);
  fade(one(root, ".slot > .bg"), 200, 120);
  rise(all(root, ".slot > :not(.bg)"), 160);
}

/** The hand reaches for the old decision in the record, and brings it to the front. */
export function hand(root: Root) {
  const row = one(root, ".rows .lit");
  if (!row) return ask(root, 140);
  const side = [
    { transformOrigin: "100% 0", transform: "scaleX(0)" },
    { transformOrigin: "100% 0", transform: "none" },
  ];
  run(one(row, ".bg"), side, 220);
  carry(one(root, ".slot > .bg"), look(row, true), 140, 560);
  carryWords(one(root, ".slot h2"), wordsIn(one(row, ".t")), 140, 560);
  rise([one(root, ".slot .rule"), ...all(root, ".slot .set > *")], 320);
}

/** The older decision lights up in the record, and its words come across to stand beside the new one. */
export function clash(root: Root, delay: number) {
  const row = one(root, ".rows .lit");
  const older = one(root, ".slot .was b");
  run(one(root, ".slot > .bg"), from(28), 360, ARRIVE, delay);
  if (row && older) {
    run(one(row, ".bg"), FADE, 220);
    carryWords(older, wordsIn(one(row, ".t")), delay + 140, 560);
  }
  const rest = all(root, ".slot > :not(.bg):not(.pair), .slot .pair small, .slot .now, .slot .set > *");
  rise(row && older ? rest : [...rest, older], delay + 60, 25);
}

/** What the agent does has changed: its mark, its word and what's under it. Some marks turn into each other themselves. */
export function agent(root: Root, was: Before, changed: { face: boolean; under: boolean }) {
  if (changed.face) {
    ghost(was.face);
    const up = [
      { opacity: 0, transform: "translateY(14px) scale(.86)" },
      { opacity: 1, transform: "none" },
    ];
    if (one(root, ".face.hand")) run(one(root, ".agent .face"), up, 320);
    else fade(one(root, ".agent .face"));
  }
  ghost(was.word);
  rise([one(root, ".agent .state"), changed.under ? one(root, ".agent .who") : null], 40);
}

/** The agent speaks where its hand or the question was. The block only changes its shape. */
export function speak(root: Root, was: Before) {
  ghost(was.choice);
  if (was.slot) carry(one(root, ".slot > .bg"), was.slot, 0, 420);
  else run(one(root, ".slot > .bg"), from(28), 360);
  rise([one(root, ".slot .rule"), one(root, ".slot .from"), ...all(root, ".slot .set > *")], 0, 25);
  fade(one(root, ".slot .speech"), 160, 80);
}

/** The block of colour leaves, or a quiet one takes its place. */
export function quiet(root: Root, was: Before) {
  ghost(was.slot);
  fade(one(root, ".slot > .bg"));
}

/** New things in the record. */
export const land = (rows: Element[]) =>
  rise(
    rows.flatMap((row) => [one(row, ".t"), one(row, ".tag")]),
    0,
    35,
  );

/** The item that a link named is brought into view and marked for a moment. It gives back what stops that. */
export function pointOut(row: HTMLElement, done: () => void) {
  row.scrollIntoView({ block: "center", behavior: calm() ? "auto" : "smooth" });
  const mark = one(row, ".here");
  const there = [{ opacity: 0 }, { opacity: 1, offset: 0.08 }, { opacity: 1, offset: 0.8 }, { opacity: 0 }];
  const move = mark?.animate(there, { duration: POINT_OUT_MS, easing: "linear", fill: "both" });
  let left = false;
  move?.finished.then(
    () => left || done(),
    () => undefined,
  );
  return () => {
    left = true;
    move?.cancel();
  };
}

/** The record turns to its other page. */
export const turnPage = (root: Root) => rise(all(root, ".rows li"), 0, 20);

// ---- the decisions

const DRAW_MS = 420;
const LINES = { join: 260, swap: 420, clash: 560 };
/** The last column comes in this much after the first one, however many there are. */
const COLUMNS_MS = 320;

function drawLines(lines: Element[], delays: (kind: keyof typeof LINES) => number) {
  for (const line of lines) {
    const kind = (Object.keys(LINES) as (keyof typeof LINES)[]).find((name) => line.classList.contains(name));
    if (!kind) continue;
    if (line.classList.contains("head")) fade(line, 120, delays(kind) + DRAW_MS * 0.6);
    else {
      const drawn = [
        { strokeDasharray: "1 1", strokeDashoffset: 1 },
        { strokeDasharray: "1 1", strokeDashoffset: 0 },
      ];
      run(line, drawn, DRAW_MS, CARRY, delays(kind));
    }
  }
}

/**
 * Decisions come in meeting by meeting, then the lines that join them. The picked one's words don't, when they're
 * already on their way from another page.
 */
export function draw(root: Root, titleCame = false) {
  if (!one(root, ".plan")) {
    const around = "h2, li, .open > *, .the-title ~ *";
    const parts = all(root, ".list section").map((section) =>
      titleCame && one(section, ".the-title") ? all(section, around).filter((el) => !one(el, ".the-title")) : [section],
    );
    return parts.forEach((els, i) => {
      rise(els, i * 40, 0);
    });
  }
  const nodes = all(root, ".node");
  const last = Math.max(1, ...nodes.map((node) => Number(node.dataset.column)));
  const gap = Math.min(45, COLUMNS_MS / last);
  all(root, ".plan .m").forEach((meeting, i) => {
    run(meeting, from(6), MS.arrive, ARRIVE, i * gap);
  });
  fade(one(root, ".plan .areas"));
  for (const node of nodes) {
    const coming = titleCame && one(node, ".the-title") ? one(node, ".bg") : node;
    run(coming, from(8), MS.arrive, ARRIVE, 60 + Number(node.dataset.column) * gap);
  }
  drawLines(all(root, "[data-line]"), (kind) => LINES[kind]);
  for (const pill of all(root, ".pill")) fade(pill, MS.arrive, pill.classList.contains("y") ? 700 : 560);
}

/** Another decision is picked. The one block of colour goes there, and the column beside it tells about it. */
export function pick(root: Root, was: Before) {
  carry(one(root, ".node.picked > .bg"), was.picked, 0, 320);
  const words = one(root, ".node.picked > span");
  const body = words && getComputedStyle(document.body).color;
  if (body && was.picked && !calm()) run(words, [{ color: body }, { color: "#fff" }], 100, "linear", 90);
  rise(all(root, ".panel > *, .list .open > *"), 0, 22, 8);
}

/** Something was decided, replaced or found. What was there goes to its new place, and what's new comes after it. */
export function rearrange(root: Root, was: Before) {
  const fresh: HTMLElement[] = [];
  for (const el of all(root, "[data-at]")) {
    const old = was.places.get(el.dataset.at ?? "");
    const to = el.getBoundingClientRect();
    if (!old) fresh.push(el);
    else if (!calm() && (Math.abs(old.box.left - to.left) > 1 || Math.abs(old.box.top - to.top) > 1)) {
      const start = `translate(${old.box.left - to.left}px, ${old.box.top - to.top}px)`;
      run(el, [{ transform: start }, { transform: "none" }], 420, CARRY);
    }
  }
  rise(fresh, was.places.size > 0 ? 200 : 0);
  const lines = all(root, "[data-line]").filter((line) => !was.lines.has(lineOf(line)));
  drawLines(lines, () => 360);
  for (const pill of all(root, ".pill")) {
    if (lines.some((line) => line.dataset.line === pill.dataset.of)) fade(pill, 200, 700);
  }
}

/** What was asked for has come, after the page was there. */
export const come = (root: Root) => rise(all(root, `${PARTS}, .the-title, .panel > *`), 0);

// ---- one page turning into another

/** What comes up around the things that travel, on every page but the board. */
const PARTS = ".stage > :not(.bar):not(.find):not(.the-title):not(.scroll):not(.list), .facts > div";

let left: { was: Before; at: number; from: string } | null = null;
const FRESH_MS = 3_000;

/** Call it just before going to another page. */
export function leave(page: string) {
  left = { was: before(document), at: performance.now(), from: page };
}

/**
 * What is the same thing on both pages travels, and the rest comes up around it. It's true if a title came along from
 * the other page.
 */
export function arrive(root: HTMLElement, page: string): boolean {
  const old = left;
  left = null;
  if (!old || old.from === page || performance.now() - old.at > FRESH_MS) return false;
  if (calm()) {
    run(root, [], 0);
    return false;
  }
  carry(one(root, ".side > .bg"), old.was.side, 0, 360);
  const parts =
    page === "board"
      ? ".agent > div, .point > *, .slot > :not(.bg), .talk, .rec header, .rows"
      : ".stage > :not(.bar):not(.the-title):not(.scroll):not(.list), .rail > :not(.bg)";
  const title = one(root, ".the-title");
  const came = title !== null && old.was.theTitle.length > 0;
  // What's under a title that travels waits until it has passed.
  rise(all(root, parts), came && page !== "board" ? 180 : 60);
  if (came) carryWords(title, old.was.theTitle);
  else if (!one(root, ".plan, .list")) rise([title]);
  if (page !== "board") return came;
  const face = one(root, ".agent .face");
  if (face && old.was.face) {
    ghost(old.was.word);
    carry(face, { ...old.was.face, block: true }, 0, 420);
  } else becomeMark(face, old.was);
  return came;
}

/** The consent block shrinks into the agent's mark. */
function becomeMark(face: HTMLElement | null, was: Before) {
  if (!face) return;
  ghost(was.slot, face.getBoundingClientRect());
  const grow = [
    { opacity: 0, transform: "scale(.86)" },
    { opacity: 1, transform: "none" },
  ];
  run(face, grow, MS.arrive, ARRIVE, 240);
}

// ---- the way into a call

/** The setup becomes the agent on its way, each state of the way the next, and what kept it out the setup again. */
export function turn(root: Root, was: Before) {
  const face = one(root, ".way .face");
  if (!face) {
    ghost(was.face);
    ghost(was.word);
    if (was.face) ghost(was.slot);
    rise(all(root, ".stage > :not(.bar):not(form), .stage > form > *, .way > *"), 40);
    return;
  }
  if (!was.face) {
    becomeMark(face, was);
    rise([...all(root, ".agent > div, .steps li"), one(root, ".way > .stop")], 120);
    if (one(root, ".slot")) ask(root, 160);
    return;
  }
  agent(root, was, { face: was.face.copy.getAttribute("class") !== face.getAttribute("class"), under: true });
  rise(all(root, ".steps .now"), 60, 30, 6);
  if (was.slot) {
    ghost(was.choice);
    ghost(was.slot);
  }
  ask(root, 120);
}

/** The line under the chosen place slides there, and its checks come up. */
export function place(root: Root, was: Before) {
  carry(one(root, ".places .under"), was.under, 0, 360);
  rise(all(root, ".ready li").slice(0, 2), 0, 30, 6);
}
