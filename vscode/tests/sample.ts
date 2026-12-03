import meeting from "@buildberry/contracts/samples/meeting/decisions.json" with { type: "json" };
import type { DecisionFile, SharedDecision } from "../src/core/decisions";

/** The `shared` halves of the sample meeting's decisions. */
export const sample = meeting.map((record) => record.shared) as SharedDecision[];

/** One file for each of them, as a project keeps them. */
export const sampleFiles: DecisionFile[] = sample.map((d) => ({
  name: `${d.id}.json`,
  text: JSON.stringify(d, null, 2),
}));
