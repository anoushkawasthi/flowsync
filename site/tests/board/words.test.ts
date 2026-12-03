import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { brand } from "@buildberry/contracts";
import { expect, test } from "vitest";
import { clock, day, spell, when } from "@/lib/words";

const SRC = path.join(import.meta.dirname, "../../src");
const files = readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((name) => /\.(tsx?|css)$/.test(name))
  .map((name) => [name, readFileSync(path.join(SRC, name), "utf8")] as const);

test.each(files)("%s takes the names from contracts/brand.json", (_, text) => {
  for (const { name } of Object.values(brand)) expect(text).not.toMatch(new RegExp(`\\b${name}\\b`));
  expect(text).not.toMatch(/\p{Script=Devanagari}/u);
});

test.each(files)("%s loads nothing from the network", (_, text) => {
  expect(text).not.toMatch(/https?:\/\//);
});

test("times are those of the place where the meeting was", () => {
  const began = "2026-11-30T15:00:00+05:30";
  expect(clock(began, 72 * 60_000)).toBe("16:12");
  expect(day("2026-12-01T00:30:00+05:30")).toBe("1 Dec");
  expect(clock("2026-11-30T15:00:00-03:30")).toBe("15:00");
  const meeting = { id: "meeting-1", title: "A", mode: "table", people: [], words: [], began_at: began } as const;
  expect(when({ ...meeting, people: [], words: [], length: 38 * 60_000 })).toBe("Mon 30 Nov, 38 min");
  expect([spell(1_000), spell(40_000), spell(120_000)]).toEqual(["1 second", "40 seconds", "2 minutes"]);
});
