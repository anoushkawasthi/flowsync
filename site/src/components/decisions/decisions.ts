// What the decisions are and how they're tied, worked out from their records. No drawing.

import type { DecisionId, DecisionMoment, DecisionRecord, Meeting } from "@buildberry/contracts";
import { nameOf } from "@/components/board/scene";
import type { Live } from "@/lib/live";

export const idOf = (record: DecisionRecord) => record.shared.id;

/** The ones on the map and the list. An idea, or one that was taken back, isn't a decision of the team. */
const isShown = ({ shared }: DecisionRecord) => shared.status !== "idea" && shared.status !== "withdrawn";
export const shownOf = (records: DecisionRecord[]) => records.filter(isShown);

const timeOf = ({ shared }: DecisionRecord) => Date.parse(shared.decided_at);
export const oldestFirst = (a: DecisionRecord, b: DecisionRecord) =>
  timeOf(a) - timeOf(b) || (idOf(a) < idOf(b) ? -1 : 1);

export const isGone = ({ shared }: DecisionRecord) => shared.status === "replaced" || shared.status === "withdrawn";

const TAGS = {
  final: { look: "final", word: "Final" },
  needs_another_look: { look: "wait", word: "Look again" },
  replaced: { look: "gone", word: "Replaced" },
  idea: { look: "gone", word: "Just an idea" },
  withdrawn: { look: "gone", word: "Taken back" },
} as const;
export const tagOf = ({ shared }: DecisionRecord) => TAGS[shared.status];

// ---- how they're tied

export const TIES = ["Replaced by", "Conflicts with", "Replaces", "Depends on", "Needed by"] as const;
export interface Tie {
  word: (typeof TIES)[number];
  to: DecisionRecord[];
}

/**
 * How a decision is tied to others. A tie that only the other one names counts too. A conflict is over when one of the
 * two doesn't hold any more.
 */
export function tiesOf(record: DecisionRecord, all: DecisionRecord[]): Tie[] {
  const { id, replaced_by, replaces, depends_on, conflicts_with } = record.shared;
  const also = (names: (other: DecisionRecord["shared"]) => DecisionId[]) =>
    all.filter(({ shared }) => names(shared).includes(id)).map(idOf);
  const ids: Record<Tie["word"], DecisionId[]> = {
    "Replaced by": [...(replaced_by ? [replaced_by] : []), ...also((other) => other.replaces)],
    "Conflicts with": [...conflicts_with, ...also((other) => other.conflicts_with)],
    Replaces: [...replaces, ...also((other) => (other.replaced_by ? [other.replaced_by] : []))],
    "Depends on": depends_on,
    "Needed by": also((other) => other.depends_on),
  };
  return TIES.map((word) => ({
    word,
    to: all.filter(
      (other) =>
        idOf(other) !== id &&
        ids[word].includes(idOf(other)) &&
        (word !== "Conflicts with" || !(isGone(record) || isGone(other))),
    ),
  })).filter(({ to }) => to.length > 0);
}

// ---- the search

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** Every word of the search is in its title, choice, reason, exact words, what was turned down or what it covers. */
export function matches({ shared, private: own }: DecisionRecord, search: string): boolean {
  const text = plain(
    [
      shared.title,
      shared.choice,
      shared.why,
      own.moment?.words ?? "",
      ...shared.rejected.map((one) => one.option),
      ...shared.covers.areas,
    ].join("\n"),
  );
  return plain(search)
    .split(/\s+/)
    .every((word) => text.includes(word));
}

// ---- areas

export const OTHER = "Other";
const key = (area: string) => plain(area.trim());

/**
 * One area for each decision. A record can name several, so it's the one that most others share. What was replaced goes
 * where its replacement is, and with more than `most` areas the ones with the fewest decisions become "Other".
 */
export function areasOf(records: DecisionRecord[], most: number): Map<DecisionId, string> {
  const names = new Map<string, string>();
  const sizes = new Map<string, number>();
  for (const { shared } of records) {
    for (const area of new Set(shared.covers.areas.map(key).filter(Boolean))) {
      sizes.set(area, (sizes.get(area) ?? 0) + 1);
    }
    for (const area of shared.covers.areas) {
      if (!names.has(key(area))) names.set(key(area), area.trim()[0]?.toUpperCase() + area.trim().slice(1));
    }
  }
  const byId = new Map(records.map((one) => [idOf(one), one]));
  const own = ({ shared }: DecisionRecord): string | null =>
    shared.covers.areas
      .map(key)
      .filter(Boolean)
      .reduce<string | null>(
        (best, area) => (best === null || (sizes.get(area) ?? 0) > (sizes.get(best) ?? 0) ? area : best),
        null,
      );
  const areaOf = (record: DecisionRecord): string | null => {
    let last = record;
    const seen = new Set<DecisionId>();
    while (last.shared.replaced_by && !seen.has(idOf(last))) {
      seen.add(idOf(last));
      const next = byId.get(last.shared.replaced_by);
      if (!next) break;
      last = next;
    }
    return own(last) ?? own(record);
  };

  const found = new Map(records.map((one) => [idOf(one), areaOf(one)]));
  const used = new Map<string, number>();
  for (const area of found.values()) if (area !== null) used.set(area, (used.get(area) ?? 0) + 1);
  const hasOther = [...found.values()].includes(null);
  const largest = [...used].sort((a, b) => b[1] - a[1]).map(([area]) => area);
  const kept = new Set(used.size + Number(hasOther) > most ? largest.slice(0, most - 1) : largest);
  return new Map(
    [...found].map(([id, area]) => [id, area !== null && kept.has(area) ? (names.get(area) ?? OTHER) : OTHER]),
  );
}

/** The list: the decisions of each area, the newest first. "Other" is the last one. */
export function listOf(records: DecisionRecord[], areas: Map<DecisionId, string>) {
  const newest = [...records].sort(oldestFirst).reverse();
  const areaOf = (one: DecisionRecord) => areas.get(idOf(one)) ?? OTHER;
  return [...new Set(newest.map(areaOf))]
    .map((area) => ({ area, decisions: newest.filter((one) => areaOf(one) === area) }))
    .sort((a, b) => Number(a.area === OTHER) - Number(b.area === OTHER));
}

// ---- one decision

const NO_CLIP: Record<NonNullable<DecisionMoment["no_clip"]>, string> = {
  being_cut: "The voice is being cut out of the meeting. It’ll be here in a moment.",
  no_sound: "There’s no sound of this moment, only the words.",
  failed: "The voice couldn’t be cut out of the meeting. The words are kept.",
  deleted: "Voices from this meeting were deleted. The words are kept.",
};

/** Either a clip to play, or why there's none. */
export type Voice = { clip: string } | { why: string };

export function voiceOf({ private: { moment, thread, sheet } }: DecisionRecord): Voice {
  if (!moment && thread) return { why: "It was decided in a Slack thread, so there’s nothing to hear." };
  if (!moment && sheet) return { why: "It was written in the team’s sheet, so there’s nothing to hear." };
  if (!moment) return { why: "It was typed and never said aloud, so there’s nothing to hear." };
  if (moment.clip) return { clip: `/api/clips/${encodeURIComponent(moment.clip)}` };
  return { why: NO_CLIP[moment.no_clip ?? "failed"] };
}

/** The address, if it's an https one on a host that's right. Anything else isn't a link. */
function linkOn(address: string | null | undefined, isRight: (host: string) => boolean): string | null {
  if (!address) return null;
  try {
    const url = new URL(address);
    return url.protocol === "https:" && isRight(url.hostname) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

/** The Slack thread it was decided in. */
export const threadOf = ({ private: { thread } }: DecisionRecord) =>
  linkOn(thread, (host) => host === "slack.com" || host.endsWith(".slack.com"));

/** The team's Google Sheet it was written in. */
export const sheetOf = ({ private: { sheet } }: DecisionRecord) => linkOn(sheet, (host) => host === "docs.google.com");

export const isBeingCut = ({ private: { moment } }: DecisionRecord) => moment?.no_clip === "being_cut";

/** One line of the talk. The exact words of the decision are `key`, with what else was said in that line around them. */
export interface Said {
  id: string;
  who: string;
  before: string;
  key: string;
  after: string;
  start: number;
  end: number;
}
const LINES_BEFORE = 2;
const LINES_AFTER = 1;
/** Talk before or after a silence this long is about something else. */
const LONG_SILENCE = 8_000;

/** The exact words, with the talk around them if the meeting still has it. */
export function talkOf({ private: { moment } }: DecisionRecord, meeting: Live | null): Said[] {
  if (!moment) return [];
  const alone: Said = {
    id: "words",
    who: moment.speaker ?? "Someone",
    before: "",
    key: moment.words,
    after: "",
    start: moment.start,
    end: moment.end,
  };
  if (!meeting) return [alone];
  const lines = meeting.lines.filter((line) => line.settled).sort((a, b) => a.start - b.start);
  const at = lines.findIndex((line) => line.start <= moment.start && line.end >= moment.end);
  if (at < 0 || !lines[at].text.includes(moment.words)) return [alone];
  let [first, last] = [at, at];
  while (first > 0 && at - first < LINES_BEFORE && lines[first].start - lines[first - 1].end < LONG_SILENCE) first--;
  while (last < lines.length - 1 && last - at < LINES_AFTER && lines[last + 1].start - lines[last].end < LONG_SILENCE)
    last++;
  return lines.slice(first, last + 1).map((line, i) => {
    const said = { id: line.id, who: nameOf(meeting, line.speaker), start: line.start, end: line.end };
    if (first + i !== at) return { ...said, before: line.text, key: "", after: "" };
    const place = line.text.indexOf(moment.words);
    return {
      ...said,
      who: moment.speaker ?? said.who,
      before: line.text.slice(0, place).trimEnd(),
      key: moment.words,
      after: line.text.slice(place + moment.words.length).trimStart(),
    };
  });
}

export interface Happened {
  what: string;
  when: string;
}

/** What has happened to a decision, as far as the records say. */
export function historyOf(record: DecisionRecord, all: DecisionRecord[]): Happened[] {
  const { shared, private: own } = record;
  const tied = (word: Tie["word"]) => tiesOf(record, all).find((tie) => tie.word === word)?.to ?? [];
  const by = own.confirmed_by ? ` by ${own.confirmed_by}` : "";
  const started = shared.status === "idea" ? `Kept as an idea${by}` : `Made final${by}`;
  return [
    { what: started, when: shared.decided_at },
    ...tied("Replaces").map((old) => ({ what: `Took the place of “${old.shared.title}”`, when: shared.decided_at })),
    ...tied("Replaced by").map((next) => ({
      what: `Replaced by “${next.shared.title}”`,
      when: next.shared.decided_at,
    })),
  ];
}

export const meetingOf = ({ shared }: DecisionRecord, meetings: Meeting[]): Meeting | null =>
  meetings.find((one) => one.id === shared.meeting_id) ?? null;

/** "While there are fewer than 200 people at once." goes under "Holds while". */
export function holdsWhile(condition: string): string {
  const rest = condition.trim().replace(/^(while|as long as)\s+/i, "");
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

/** "server/api/**" is everything in that folder. */
export const fileName = (pattern: string) => pattern.replace(/\/\*\*?$/, "");

// ---- the voice and its words

/** When each word is said in the clip, in seconds. Null when it isn't known where in the meeting the clip begins. */
export function secondsOf({ private: { moment } }: DecisionRecord, start: number, end: number, words: number) {
  const from = moment?.clip_start ?? null;
  if (from === null) return null;
  return Array.from({ length: words }, (_, i) => (start - from + ((end - start) * i) / words) / 1000);
}
