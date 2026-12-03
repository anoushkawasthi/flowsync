// What a page for a Google Meet call shows, worked out from what it knows. Nothing here draws or moves anything.

import { brand, type CallState, type OnTheWay } from "@buildberry/contracts";
import type { AgentLook } from "@/components/board/scene";
import { isOn, type Live } from "@/lib/live";

const AGENT = brand.agent.name;

/** The only kind of address that the agent's browser ever opens. */
const LINK = /^https:\/\/meet\.google\.com\/[a-z]{3}-[a-z]{4}-[a-z]{3}$/;
export const isCall = (link: string) => LINK.test(link);
export const codeOf = (link: string) => link.slice(link.lastIndexOf("/") + 1);
export const NOT_A_CALL =
  "That isn’t a call’s link. Copy the call’s whole address, from https to the code like abc-defg-hij.";

/** On its way, and not kept out. */
export type Going = OnTheWay & { state: "opening" | "asking" | "in_call" };
export const isGoing = (way: OnTheWay | null | undefined): way is Going => !!way && way.state !== "problem";

/** What this page knows about the calls. */
export interface Known {
  /** What the program said last. Nothing before the first answer. */
  state: CallState | null;
  /** The way that this page asked for or saw going. Any other is an old story. */
  mine: string | null;
  /** The program took what this page asked for, and no longer knows it. */
  lost: boolean;
}

export type CallScene =
  | { kind: "connecting" }
  /** There's no link, or one that isn't a call's. */
  | { kind: "link"; wrong: boolean }
  | { kind: "form" }
  | { kind: "way"; way: OnTheWay }
  /** This call's meeting is on, so its board is the page for it. */
  | { kind: "board" }
  /** Another meeting is on, and only one can be. */
  | { kind: "other"; title: string; since: string };

/** The agent's way into a call, if this page has something to say about it. */
export function wayOf({ state, mine }: Known, call: string | null): OnTheWay | null {
  const way = state?.way ?? null;
  if (!way || (call !== null && way.call !== call)) return null;
  return isGoing(way) || way.request === mine ? way : null;
}

export function callScene(call: string, live: Live, known: Known): CallScene {
  if (!isCall(call)) return { kind: "link", wrong: call !== "" };
  if (!live.ready || !known.state) return { kind: "connecting" };
  const way = wayOf(known, call);
  // The program may say so a moment before the board hears of it.
  if (known.state.on?.call === call) return { kind: "board" };
  if (isOn(live) && live.meeting) {
    // The meeting has just begun, and which call it's in is the next thing that the program says.
    if (isGoing(way)) return { kind: "way", way };
    return { kind: "other", title: live.meeting.title, since: live.meeting.began_at };
  }
  return way ? { kind: "way", way } : { kind: "form" };
}

/** Ask again soon: something is about to change that only the program knows. */
export function isWaiting(live: Live, state: CallState | null): boolean {
  if (!state || isGoing(state.way)) return true;
  return isOn(live) && live.meeting?.mode === "meet" && state.on?.meeting !== live.meeting.id;
}

const WORDS = { opening: "Opening your call", asking: "Asking to be let in", in_call: "In your call" };

export function lookOf(way: OnTheWay, live: Live): AgentLook {
  const behind = !live.connected;
  const look = { flag: null, behind, note: null };
  if (way.state === "problem") {
    return { ...look, word: "Not in your call", face: "off", flag: "warning", under: `${AGENT}, ${brand.agent.label}` };
  }
  const under = behind
    ? `Can’t reach ${brand.product.name}. Trying again.`
    : way.state === "in_call"
      ? "The meeting is starting"
      : `${AGENT}, ${brand.agent.label}`;
  return { ...look, word: WORDS[way.state], face: way.state === "in_call" ? "listening" : "thinking", under };
}

export interface Step {
  name: string;
  look: "done" | "now" | "later";
}

/** The way there, and how far it is. */
export function stepsOf({ state }: OnTheWay): Step[] {
  if (state === "problem") return [];
  const at = { opening: 0, asking: 1, in_call: 2 }[state];
  return ["Open the call", "Be let in", "Start the meeting"].map((name, i) => ({
    name,
    look: i < at ? "done" : i === at ? "now" : "later",
  }));
}

/** Problems that somebody solves in the agent's own browser. */
export const inItsBrowser = ({ problem }: OnTheWay) => problem === "signed_out" || problem === "no_way_in";

/** Another name is another step, and the page moves from one to the next. */
export const stepName = (way: OnTheWay | null, otherwise: string) =>
  way ? `way ${way.state} ${way.problem ?? ""}` : otherwise;
