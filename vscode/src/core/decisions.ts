// Reads decision files. Nothing here needs VS Code.
import type { DecisionStatus, SharedDecision } from "@buildberry/contracts";

export type { DecisionStatus, SharedDecision };

/** Where a project keeps its decisions, from its top folder. */
export const DECISIONS_FOLDER = ".buildberry/decisions";

export interface DecisionFile {
  /** The file's name, such as `decision-rest-api.json`. */
  name: string;
  text: string;
}

export interface Problem {
  file: string;
  /** One plain line to show. */
  message: string;
}

export interface ReadResult {
  decisions: SharedDecision[];
  problems: Problem[];
}

const STATUSES: readonly DecisionStatus[] = ["idea", "final", "replaced", "needs_another_look", "withdrawn"];
const ID = /^decision-[a-z0-9]+(-[a-z0-9]+)*$/;
const MEETING_ID = /^meeting-[a-z0-9]+(-[a-z0-9]+)*$/;

export function isDecisionId(value: unknown): value is string {
  return typeof value === "string" && value.length <= 80 && ID.test(value);
}

/** Reads every file, keeps the good ones and says in one line what's wrong with each of the others. */
export function readDecisions(files: readonly DecisionFile[]): ReadResult {
  const decisions: SharedDecision[] = [];
  const problems: Problem[] = [];
  const seen = new Map<string, string>();
  for (const file of [...files].sort((a, b) => a.name.localeCompare(b.name))) {
    const result = readDecision(file.text);
    if (typeof result === "string") {
      problems.push({ file: file.name, message: `${file.name} was skipped: ${result}.` });
      continue;
    }
    const earlier = seen.get(result.id);
    if (earlier !== undefined) {
      problems.push({ file: file.name, message: `${file.name} was skipped: ${earlier} has the same id.` });
      continue;
    }
    seen.set(result.id, file.name);
    decisions.push(result);
  }
  return { decisions, problems };
}

/** The decision, or what's wrong with it in a few words. */
export function readDecision(text: string): SharedDecision | string {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return "it isn't valid JSON";
  }
  if (!isObject(value)) return "it isn't a decision";
  const wrong = firstWrongField(value);
  return wrong === null ? (value as unknown as SharedDecision) : `"${wrong}" is missing or wrong`;
}

function firstWrongField(d: Record<string, unknown>): string | null {
  const covers = d.covers;
  const checks: [string, boolean][] = [
    ["id", isDecisionId(d.id)],
    ["title", isText(d.title)],
    ["choice", isText(d.choice)],
    ["why", typeof d.why === "string"],
    ["rejected", isList(d.rejected, (r) => isObject(r) && isText(r.option) && typeof r.why === "string")],
    ["status", typeof d.status === "string" && (STATUSES as readonly string[]).includes(d.status)],
    ["conditions", isList(d.conditions, (c) => isObject(c) && isText(c.text))],
    ["covers", isObject(covers) && isList(covers.files, isText) && isList(covers.areas, isText)],
    ["replaces", isList(d.replaces, isDecisionId)],
    ["replaced_by", d.replaced_by === null || isDecisionId(d.replaced_by)],
    ["depends_on", isList(d.depends_on, isDecisionId)],
    ["conflicts_with", isList(d.conflicts_with, isDecisionId)],
    ["decided_at", typeof d.decided_at === "string" && !Number.isNaN(Date.parse(d.decided_at))],
    ["meeting_id", d.meeting_id === null || (typeof d.meeting_id === "string" && MEETING_ID.test(d.meeting_id))],
  ];
  return checks.find(([, ok]) => !ok)?.[0] ?? null;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isText(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isList(value: unknown, item: (value: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(item);
}

/** The status in plain words. */
export function statusWords(status: DecisionStatus): string {
  return status === "needs_another_look" ? "needs another look" : status;
}
