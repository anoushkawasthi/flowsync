import { brand } from "@buildberry/contracts";
import { PLACES, type Point, type Row, type Title } from "@/components/board/scene";
import { day, weekday } from "@/lib/words";

export type SceneId = "talk" | "decision" | "settled" | "hand" | "pull-request" | "start";
export type AgentFace = "listening" | "hand" | "speaking";

export interface TalkLine {
  who: string;
  words: string;
}

export type TourSlot =
  | { kind: "question"; rule: string }
  | { kind: "settled"; text: string }
  | { kind: "hand"; rule: string; title: Title }
  | { kind: "answer"; rule: string; text: string; from: Title; day: string };

export interface Place {
  number: number;
  title: Title;
  look: Row["look"];
  tag: string;
}

export interface Shot {
  view: "talk" | "board" | "pull-request" | "start";
  meeting: { title: string; minutes: number };
  agent: AgentFace;
  point: Point;
  slot: TourSlot | null;
  talk: TalkLine[];
  rows: Place[];
  comment: boolean;
}

export interface Step {
  id: string;
  scene: SceneId;
  at: number;
  words?: [number, number];
  shot: Shot;
}

export interface Scene {
  id: SceneId;
  title: string;
  words: string;
  track: number;
  rest: string;
  restAt: number;
}

export const PLACES_SHOWN = PLACES;
const AGENT = brand.agent.name;
const REVIEW = brand.pr_check.name;
const at = (date: string) => `${date}T10:00:00+05:30`;
const meetingOn = (date: string) => `Meeting on ${weekday(at(date))}`;

export const DECISION: Title = { text: "Keep login sessions in Postgres", out: ["Redis"] };
export const DECIDED_ON = day(at("2026-11-12"));
export const RULE = "Login sessions are kept in Postgres, not in Redis.";
export const WHY = "One server less to run.";
export const AGAINST = `Goes against a decision from ${DECIDED_ON}`;
export const NOT_BLOCKED = "Nothing is blocked. The pull request can still be merged.";

export const SCENES: Scene[] = [
  {
    id: "talk",
    title: "Talk",
    words: `Two teammates talk about where login sessions should live. ${AGENT} listens and says nothing.`,
    track: 130,
    rest: "talk",
    restAt: 0.9,
  },
  {
    id: "decision",
    title: "A decision",
    words: "What was said becomes one line on the board. Under it is one question: Final, or just an idea?",
    track: 150,
    rest: "heard",
    restAt: 0.9,
  },
  {
    id: "settled",
    title: "Settled",
    words:
      "One press on Final. The decision takes a numbered place and keeps it, and the rest of the meeting fills in around it.",
    track: 190,
    rest: "job",
    restAt: 0.9,
  },
  {
    id: "hand",
    title: "Raised hand",
    words: `Three weeks later, somebody wants Redis after all. ${AGENT} raises its hand and waits. When it’s called on, it says in one sentence what was decided, and why.`,
    track: 230,
    rest: "hand",
    restAt: 0.58,
  },
  {
    id: "pull-request",
    title: "Pull request",
    words: `Then a code change tries the same thing. ${REVIEW} leaves one comment that quotes the decision, with a link to it once the board’s address is set. It never blocks the merge.`,
    track: 160,
    rest: "comment",
    restAt: 0.9,
  },
  {
    id: "start",
    title: "Start a meeting",
    words: "It works at the table, in Google Meet or from a recording.",
    track: 110,
    rest: "start",
    restAt: 0.9,
  },
];

const nothing = (text: string): Point => ({ kind: "nothing", id: text, text });
const item = (number: number, text: string, meeting: string): Point => ({
  kind: "item",
  id: `${meeting}-${number}`,
  card: `${meeting}-${number}`,
  number,
  title: { text, out: [] },
  gone: false,
  notes: [],
});
const place = (number: number, text: string, look: Row["look"], tag: string, out: string[] = []): Place => ({
  number,
  title: { text, out },
  look,
  tag,
});

const FIRST_TALK: TalkLine[] = [
  { who: "Kabir", words: "Mujhe Postgres better lag raha hai, woh already hai." },
  { who: "Asha", words: "Okay, final karte hain. Sessions Postgres mein, Redis nahi." },
];
const REDIS_TALK: TalkLine[] = [
  { who: "Asha", words: "Waise login thoda slow lag raha hai. Sessions ko Redis mein daal dein kya?" },
  { who: "Kabir", words: "Hmm, Redis fast toh hoga. Kar dete hain." },
];

const FIRST = { title: meetingOn("2026-11-12"), minutes: 0 };
const SESSIONS = place(1, DECISION.text, "final", "Final", DECISION.out);
const VITE = place(2, "Move the frontend from Next.js to Vite", "idea", "Idea");
const API = place(3, "The API is REST", "final", "Final", ["GraphQL"]);
const DOCS = place(4, "Write the documentation of the endpoints", "job", "Rohan");

const board: Shot = {
  view: "board",
  meeting: FIRST,
  agent: "listening",
  point: nothing("Decisions will appear here as you talk."),
  slot: null,
  talk: FIRST_TALK,
  rows: [],
  comment: false,
};

const heard: Shot = {
  ...board,
  point: item(1, DECISION.text, "first"),
  slot: { kind: "question", rule: RULE },
  rows: [place(1, DECISION.text, "wait", "Final?")],
};
const final: Shot = {
  ...heard,
  meeting: { ...FIRST, minutes: 1 },
  slot: { kind: "settled", text: "Final. Nobody owns it yet." },
  rows: [SESSIONS],
};
const idea: Shot = {
  ...final,
  meeting: { ...FIRST, minutes: 6 },
  point: item(2, VITE.title.text, "first"),
  slot: null,
  talk: [{ who: "Asha", words: "Abhi shift karna risky hai. Yeh sirf ek idea hai, decide nahi kar rahe." }],
  rows: [SESSIONS, VITE],
};
const rest: Shot = {
  ...idea,
  meeting: { ...FIRST, minutes: 11 },
  point: item(3, API.title.text, "first"),
  talk: [{ who: "Asha", words: "REST. GraphQL hamare liye overkill hai. Yeh final hai." }],
  rows: [SESSIONS, VITE, API],
};
const job: Shot = {
  ...rest,
  meeting: { ...FIRST, minutes: 14 },
  point: item(4, DOCS.title.text, "first"),
  talk: [
    { who: "Kabir", words: "Endpoints ki documentation kaun likhega?" },
    { who: "Asha", words: "Rohan likh dega, Friday tak." },
  ],
  rows: [SESSIONS, VITE, API, DOCS],
};
const week2: Shot = {
  ...job,
  meeting: { title: meetingOn("2026-11-19"), minutes: 22 },
  point: item(2, "Deploy on Vercel or on AWS Lambda?", "second"),
  talk: [],
  rows: [
    place(1, "Limit the API to 100 requests a minute", "final", "Final"),
    place(2, "Deploy on Vercel or on AWS Lambda?", "open", "Open"),
  ],
};
const week3: Shot = {
  ...week2,
  meeting: { title: meetingOn("2026-11-26"), minutes: 18 },
  point: item(2, "Every pull request needs one approval", "third"),
  rows: [
    place(1, "Look after the CI pipeline", "job", "Meera"),
    place(2, "Every pull request needs one approval", "final", "Final"),
  ],
};
const redis: Shot = {
  ...week3,
  meeting: { title: meetingOn("2026-12-03"), minutes: 3 },
  point: item(1, "Move login sessions to Redis", "fourth"),
  talk: REDIS_TALK,
  rows: [place(1, "Move login sessions to Redis", "idea", "Idea")],
};
const hand: Shot = { ...redis, agent: "hand", slot: { kind: "hand", rule: AGAINST, title: DECISION } };
const speaking: Shot = {
  ...hand,
  agent: "speaking",
  slot: {
    kind: "answer",
    rule: `Called on, ${AGENT} says`,
    text: `${DECIDED_ON} ko aapne sessions Postgres mein rakhe the, kyunki Redis ek extra server hai.`,
    from: { text: DECISION.text, out: [] },
    day: DECIDED_ON,
  },
};
const change: Shot = { ...speaking, view: "pull-request", slot: null, comment: false };
const comment: Shot = { ...change, comment: true };
const start: Shot = { ...comment, view: "start" };

export const STEPS: Step[] = [
  { id: "talk", scene: "talk", at: 0, words: [0, 0.75], shot: { ...board, view: "talk" } },
  { id: "board", scene: "decision", at: 0, shot: board },
  { id: "heard", scene: "decision", at: 0.3, shot: heard },
  { id: "final", scene: "settled", at: 0, shot: final },
  { id: "idea", scene: "settled", at: 0.35, shot: idea },
  { id: "rest", scene: "settled", at: 0.55, shot: rest },
  { id: "job", scene: "settled", at: 0.75, shot: job },
  { id: "week-2", scene: "hand", at: 0, shot: week2 },
  { id: "week-3", scene: "hand", at: 0.14, shot: week3 },
  { id: "redis", scene: "hand", at: 0.28, shot: redis },
  { id: "hand", scene: "hand", at: 0.48, shot: hand },
  { id: "speaking", scene: "hand", at: 0.68, words: [0.68, 0.9], shot: speaking },
  { id: "change", scene: "pull-request", at: 0, shot: change },
  { id: "comment", scene: "pull-request", at: 0.35, shot: comment },
  { id: "start", scene: "start", at: 0.25, shot: start },
];

export const stepOf = (id: string) => STEPS.findIndex((step) => step.id === id);

export interface Track {
  top: number;
  height: number;
}

export function whereIs(tracks: Track[], line: number): { scene: number; within: number } {
  const first = tracks[0];
  const last = tracks.at(-1);
  if (!first || !last || line < first.top) return { scene: 0, within: 0 };
  if (line >= last.top + last.height) return { scene: tracks.length - 1, within: 1 };
  const scene = tracks.findLastIndex((track) => track.top <= line);
  const track = tracks[scene] as Track;
  return { scene, within: Math.min(1, Math.max(0, (line - track.top) / track.height)) };
}

export function stepAt(scene: number, within: number): number {
  const order = (step: Step) => SCENES.findIndex((one) => one.id === step.scene);
  return Math.max(
    0,
    STEPS.findLastIndex((step) => order(step) < scene || (order(step) === scene && step.at <= within)),
  );
}

export function saidAt(step: Step, scene: number, within: number): number {
  if (!step.words) return 1;
  if (SCENES[scene]?.id !== step.scene) return 1;
  const [from, to] = step.words;
  return Math.min(1, Math.max(0, (within - from) / (to - from)));
}

export const restOf = (scene: Scene) => STEPS[stepOf(scene.rest)] as Step;

export function describe(shot: Shot): string[] {
  const talk = shot.talk.map((line) => `${line.who}: ${line.words}`);
  const title = (one: Title) => (one.out.length ? `${one.text}, not ${one.out.join(", ")}` : one.text);
  const rows = shot.rows.map((row) => `${row.number}. ${title(row.title)}: ${row.tag}`);
  const slot = shot.slot;
  const said = !slot
    ? []
    : slot.kind === "question"
      ? [slot.rule, "Final, or just an idea?"]
      : slot.kind === "settled"
        ? [slot.text]
        : slot.kind === "hand"
          ? [`${AGENT} raised its hand. ${slot.rule}: ${title(slot.title)}.`]
          : [`${slot.rule}: ${slot.text}`];
  switch (shot.view) {
    case "talk":
      return talk;
    case "pull-request":
      return [`A pull request, Move login sessions to Redis, next to the decision ${title(DECISION)}.`];
    case "start":
      return [];
    default:
      return [shot.meeting.title, ...said, ...rows, ...talk];
  }
}
