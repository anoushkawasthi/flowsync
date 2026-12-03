import type { DecisionMoment } from "@buildberry/contracts";
import { expect, test } from "vitest";
import {
  areasOf,
  historyOf,
  holdsWhile,
  idOf,
  listOf,
  matches,
  OTHER,
  secondsOf,
  shownOf,
  talkOf,
  tiesOf,
  voiceOf,
} from "@/components/decisions/decisions";
import { EVENTS, play, RECORDS } from "../sample";
import { MANY, made } from "./many";

const sample = Object.values(RECORDS);
const [disk, storage, rest, poll] = [
  RECORDS["decision-photos-on-disk"],
  RECORDS["decision-photos-in-object-storage"],
  RECORDS["decision-rest-api"],
  RECORDS["decision-poll-for-orders"],
];
const moment = (changes: Partial<DecisionMoment>): DecisionMoment => ({
  words: "Toh API REST hi rahegi.",
  speaker: "Asha",
  start: 10_000,
  end: 12_000,
  clip: null,
  clip_start: null,
  no_clip: null,
  ...changes,
});
const ties = (record: (typeof MANY)[number], all: typeof MANY) =>
  Object.fromEntries(tiesOf(record, all).map(({ word, to }) => [word, to.map(idOf)]));

test("an idea and a decision that was taken back aren't shown", () => {
  const all = (["final", "idea", "needs_another_look", "replaced", "withdrawn"] as const).map((status) =>
    made(status, { status }),
  );
  expect(shownOf(all).map((one) => one.shared.title)).toEqual(["final", "needs_another_look", "replaced"]);
});

test("the search finds a word in the title, the choice, the reason and the exact words", () => {
  const record = made(
    "login",
    { title: "Keep sessions", choice: "A row in Postgres.", why: "Tokens can’t be taken back." },
    { moment: moment({ words: "Session wala hi karte hain." }) },
  );
  for (const search of ["sessions", "POSTGRES", "tokens", "karte", "postgres keep", "  ", "séssion"]) {
    expect(matches(record, search), search).toBe(true);
  }
  for (const search of ["redis", "postgres redis"]) expect(matches(record, search), search).toBe(false);
});

test("a tie is told on both decisions, also when only one of them names it", () => {
  expect(ties(storage, sample)).toEqual({ Replaces: [idOf(disk)] });
  expect(ties(disk, sample)).toEqual({ "Replaced by": [idOf(storage)] });
  expect(ties(poll, sample)).toEqual({ "Depends on": [idOf(rest)] });
  expect(ties(rest, sample)).toEqual({ "Needed by": [idOf(poll)] });

  const [a, b] = [made("a", { conflicts_with: ["decision-b"] }), made("b")];
  expect(ties(b, [a, b])).toEqual({ "Conflicts with": ["decision-a"] });
});

test("a conflict is over when one of the two was replaced", () => {
  const [a, b] = [made("a", { conflicts_with: ["decision-b"], status: "replaced" }), made("b")];
  expect(ties(a, [a, b])).toEqual({});
  expect(ties(b, [a, b])).toEqual({});
});

test("a tie to a decision that isn't there is left out", () => {
  expect(ties(made("a", { depends_on: ["decision-gone"], replaced_by: "decision-gone" }), [])).toEqual({});
});

test("a decision goes to the area that most others share, and what was replaced to the area of its replacement", () => {
  const all = [
    made("a", { covers: { files: [], areas: ["orders", "API"] } }),
    made("b", { covers: { files: [], areas: ["api "] } }),
    made("old", { covers: { files: [], areas: ["tokens"] }, replaced_by: "decision-a", status: "replaced" }),
    made("none"),
  ];
  expect([...areasOf(all, 7).values()]).toEqual(["API", "API", "API", OTHER]);
});

test("with too many areas, the smallest ones are together at the end of the list", () => {
  const groups = listOf(MANY, areasOf(MANY, 4));
  expect(groups.map((one) => one.area)).toHaveLength(4);
  expect(groups.at(-1)?.area).toBe(OTHER);
  expect(groups.flatMap((one) => one.decisions)).toHaveLength(MANY.length);
});

test("the list has the newest decision of each area first", () => {
  const groups = listOf(sample, areasOf(sample, 7));
  expect(groups[0].decisions.map(idOf)).toEqual([idOf(storage), idOf(disk)]);
  expect(groups.map((one) => one.area)).toEqual(["Dish photos", "Order tracking", "API"]);
});

test("a decision has a clip, or says why there's none", () => {
  const voice = (changes: Partial<DecisionMoment> | null) =>
    voiceOf(made("a", {}, { moment: changes && moment(changes) }));
  expect(voice({ clip: "clip-a" })).toEqual({ clip: "/api/clips/clip-a" });
  const whys = [
    voice({ no_clip: "being_cut" }),
    voice({ no_clip: "no_sound" }),
    voice({ no_clip: "failed" }),
    voice({ no_clip: "deleted" }),
    voice(null),
  ].map((one) => ("why" in one ? one.why : ""));
  expect(whys.every(Boolean)).toBe(true);
  expect(new Set(whys).size).toBe(5);
});

test("the talk has the exact words with the lines around them", () => {
  const talk = talkOf(poll, play(EVENTS));
  expect(talk.length).toBeGreaterThan(1);
  const said = talk.filter((line) => line.key);
  expect(said.map((line) => line.key)).toEqual([poll.private.moment?.words]);
  expect(talk.map((line) => line.start)).toEqual(talk.map((line) => line.start).sort((a, b) => a - b));
});

test("without the meeting there are still the exact words", () => {
  expect(talkOf(rest, null).map(({ who, key }) => ({ who, key }))).toEqual([
    { who: rest.private.moment?.speaker, key: rest.private.moment?.words },
  ]);
  expect(talkOf(made("typed"), null)).toEqual([]);
});

test("words are timed from where the clip begins, if that's known", () => {
  const own = { moment: moment({ clip: "clip-a", clip_start: 8_000 }) };
  expect(secondsOf(made("a", {}, own), 10_000, 12_000, 4)).toEqual([2, 2.5, 3, 3.5]);
  expect(secondsOf(made("a", {}, { moment: moment({ clip: "clip-a" }) }), 10_000, 12_000, 4)).toBeNull();
});

test("the history tells when it was made final, what it replaced and what replaced it", () => {
  const says = (record: typeof disk) => historyOf(record, sample).map(({ what }) => what);
  expect(says(disk).at(-1)).toBe(`Replaced by “${storage.shared.title}”`);
  expect(says(storage).at(-1)).toBe(`Took the place of “${disk.shared.title}”`);
  expect(historyOf(disk, sample).at(-1)?.when).toBe(storage.shared.decided_at);
});

test("a condition reads on from its heading", () => {
  expect(holdsWhile("While there are fewer than 200 people at once.")).toBe("There are fewer than 200 people at once.");
  expect(holdsWhile("Only one canteen uses it.")).toBe("Only one canteen uses it.");
});

test("a decision from a Slack thread says so where its voice would be", () => {
  const thread = "https://team.slack.com/archives/C01/p1";
  expect(voiceOf(made("a", {}, { thread }))).toEqual({
    why: "It was decided in a Slack thread, so there’s nothing to hear.",
  });
  expect(voiceOf(made("b"))).toEqual({ why: "It was typed and never said aloud, so there’s nothing to hear." });
});
