// Puts decisions in the order the list shows them.
import type { DecisionStatus, SharedDecision } from "./decisions";
import { covers } from "./match";

const ORDER: Record<DecisionStatus, number> = {
  final: 0,
  needs_another_look: 1,
  idea: 2,
  replaced: 3,
  withdrawn: 4,
};

/** Final ones first, then the rest by status; newest first within a status. */
export function sortDecisions(decisions: readonly SharedDecision[]): SharedDecision[] {
  return [...decisions].sort(
    (a, b) =>
      ORDER[a.status] - ORDER[b.status] ||
      Date.parse(b.decided_at) - Date.parse(a.decided_at) ||
      a.title.localeCompare(b.title),
  );
}

export interface Groups {
  /** The decisions that cover the file, sorted. */
  forFile: SharedDecision[];
  /** All the others, sorted. */
  others: SharedDecision[];
}

/** Splits the decisions by whether they cover a file, given as a path from the project's top folder. */
export function groupForFile(decisions: readonly SharedDecision[], file: string | null): Groups {
  const forFile: SharedDecision[] = [];
  const others: SharedDecision[] = [];
  for (const decision of sortDecisions(decisions)) {
    (file !== null && covers(decision.covers.files, file) ? forFile : others).push(decision);
  }
  return { forFile, others };
}
