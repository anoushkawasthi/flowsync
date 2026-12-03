import { describe, expect, it } from "vitest";
import type { SharedDecision } from "../src/core/decisions";
import { decisionText, oneLine } from "../src/core/text";
import { sample } from "./sample";

const byId = (id: string) => sample.find((d) => d.id === id) as SharedDecision;

describe("a decision as text", () => {
  it("has the title, what was chosen, why, what else was considered and what it covers", () => {
    expect(decisionText(byId("decision-poll-for-orders"), sample)).toBe(
      [
        "Polling for order updates",
        "Status: final",
        "Decided: 2026-11-30",
        "",
        "Chosen",
        "  The order page asks the server for news every five seconds.",
        "",
        "Why",
        "  The canteen never has more than 200 people at once, so it's enough, and a server restart breaks nothing.",
        "",
        "Also considered",
        "  WebSocket: Every connection drops when the server restarts.",
        "",
        "Covers",
        "  Files: web/orders/**, server/api/orders.ts",
        "  Areas: order tracking",
        "",
        "Holds while",
        "  While there are fewer than 200 people at once.",
        "",
        "Linked decisions",
        "  Depends on: REST for the API (decision-rest-api)",
        "",
      ].join("\n"),
    );
  });

  it("says what replaced a decision", () => {
    expect(decisionText(byId("decision-photos-on-disk"), sample)).toContain(
      "Replaced by: Dish photos in object storage (decision-photos-in-object-storage)",
    );
  });

  it("keeps text as text", () => {
    const tricky = {
      ...byId("decision-rest-api"),
      title: "Fine\u202e txt.exe\u0007\n[Run](command:workbench.action.terminal.new)",
      why: "",
    };
    const text = decisionText(tricky, [tricky]);
    expect(text.split("\n")[0]).toBe("Fine txt.exe [Run](command:workbench.action.terminal.new)");
    expect(text).not.toContain("\u0007");
    expect(text).not.toContain("\u202e");
    expect(text).toContain("No reason was given.");
    expect(oneLine("a\n\tb")).toBe("a b");
  });
});
