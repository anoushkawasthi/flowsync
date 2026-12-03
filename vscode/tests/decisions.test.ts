import { describe, expect, it } from "vitest";
import { readDecision, readDecisions } from "../src/core/decisions";
import { groupForFile, sortDecisions } from "../src/core/sort";
import { sample, sampleFiles } from "./sample";

describe("reading", () => {
  it("reads every file of the sample meeting", () => {
    const { decisions, problems } = readDecisions(sampleFiles);
    expect(problems).toEqual([]);
    expect(decisions.map((d) => d.id).sort()).toEqual(sample.map((d) => d.id).sort());
  });

  it("skips a broken file with one plain line, and keeps the rest", () => {
    const files = [...sampleFiles, { name: "broken.json", text: "{ not json" }];
    const { decisions, problems } = readDecisions(files);
    expect(decisions).toHaveLength(sample.length);
    expect(problems).toEqual([{ file: "broken.json", message: "broken.json was skipped: it isn't valid JSON." }]);
    expect(problems[0]?.message).not.toContain("\n");
  });

  it("says which field is wrong", () => {
    const bad = { ...sample[0], status: "maybe" };
    expect(readDecision(JSON.stringify(bad))).toBe('"status" is missing or wrong');
    expect(readDecision("[]")).toBe("it isn't a decision");
    const { id: _, ...noId } = sample[0] as object as Record<string, unknown>;
    expect(readDecision(JSON.stringify(noId))).toBe('"id" is missing or wrong');
  });

  it("skips a second file with the same id", () => {
    const first = sampleFiles[0];
    if (!first) throw new Error("no sample");
    const { decisions, problems } = readDecisions([first, { ...first, name: "z-copy.json" }]);
    expect(decisions).toHaveLength(1);
    expect(problems[0]?.message).toBe(`z-copy.json was skipped: ${first.name} has the same id.`);
  });
});

describe("sorting", () => {
  it("puts final decisions first, newest first, and replaced ones after", () => {
    expect(sortDecisions(sample).map((d) => d.id)).toEqual([
      "decision-photos-in-object-storage",
      "decision-poll-for-orders",
      "decision-rest-api",
      "decision-photos-on-disk",
    ]);
  });

  it("puts the decisions for the open file under their own heading", () => {
    const { forFile, others } = groupForFile(sample, "server/api/orders.ts");
    expect(forFile.map((d) => d.id)).toEqual(["decision-poll-for-orders", "decision-rest-api"]);
    expect(others.map((d) => d.id)).toEqual(["decision-photos-in-object-storage", "decision-photos-on-disk"]);
  });

  it("changes with the open file", () => {
    const { forFile } = groupForFile(sample, "server/photos/upload.ts");
    expect(forFile.map((d) => d.id)).toEqual(["decision-photos-in-object-storage", "decision-photos-on-disk"]);
    expect(groupForFile(sample, null).forFile).toEqual([]);
  });
});
