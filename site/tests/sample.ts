// The sample meeting of `contracts/samples`, as a page gets it.
import type { Answer, DecisionRecord, Hand, Health, ToPage } from "@buildberry/contracts";
import decisions from "@buildberry/contracts/samples/meeting/decisions.json";
import events from "@buildberry/contracts/samples/meeting/events.json";
import others from "@buildberry/contracts/samples/other-events.json";
import { EMPTY, type Live, take } from "@/lib/live";

export const EVENTS = events as unknown as ToPage[];
export const OTHERS = others as unknown as ToPage[];
export const RECORDS = Object.fromEntries(
  (decisions as unknown as DecisionRecord[]).map((record) => [record.shared.id, record]),
);

export const play = (messages: ToPage[], from: Live = { ...EMPTY, connected: true }): Live =>
  messages.reduce(take, from);

/** The meeting as it was at this moment of its sound. */
export const at = (ms: number): Live => play(EVENTS.filter((event) => (event.at ?? 0) <= ms));

/** The meeting at every moment something happened. */
export const moments = (): Live[] => EVENTS.slice(1).map((_, i) => play(EVENTS.slice(0, i + 2)));

export const health = (live: Live, sound: Partial<Health["sound"]>, rest: Partial<Health> = {}): ToPage => {
  if (!live.health) throw new Error("the sample's snapshot has the health");
  return { ...live.health, ...rest, at: live.at, sound: { ...live.health.sound, ...sound } };
};

export const answer = (changes: Partial<Answer>): ToPage => ({
  type: "answer",
  at: null,
  answer: {
    id: "answer-9",
    question: "Why REST?",
    hand: null,
    text: "Teen screens ke liye REST kaafi hai.",
    records: ["decision-rest-api"],
    clip: null,
    voice: "speaking",
    said: "",
    ...changes,
  },
});

export const hand = (changes: Partial<Hand>): ToPage => ({
  type: "hand_up",
  at: null,
  hand: {
    id: "hand-9",
    reason: "against_a_decision",
    record: null,
    card: null,
    sentence: "Ek baat yaad dila doon.",
    lines: [],
    ...changes,
  },
});
