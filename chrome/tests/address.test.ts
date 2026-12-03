import { describe, expect, it } from "vitest";
import { checkAddress, frameAddress } from "../src/core/address";

describe("the site's address", () => {
  it.each([
    ["https://board.example.com", "https://board.example.com"],
    ["  https://board.example.com/  ", "https://board.example.com"],
    ["https://board.example.com/team/?x=1#y", "https://board.example.com/team"],
    ["http://localhost:8790", "http://localhost:8790"],
    ["http://127.0.0.1:8790/", "http://127.0.0.1:8790"],
    ["http://[::1]:3000", "http://[::1]:3000"],
  ])("%s is kept as %s", (typed, kept) => {
    expect(checkAddress(typed)).toEqual({ ok: true, address: kept });
  });

  it.each([
    "",
    "board.example.com",
    "http://board.example.com",
    "http://localhost.evil.example",
    "javascript:alert(1)",
    "file:///etc/passwd",
    "chrome://settings",
    "https://name:secret@board.example.com",
  ])("refuses %j with one plain line", (typed) => {
    const checked = checkAddress(typed);
    expect(checked.ok).toBe(false);
    if (!checked.ok) expect(checked.problem).not.toContain("\n");
  });
});

describe("the page in the panel", () => {
  it("is the meet page with the call's link", () => {
    expect(frameAddress("https://board.example.com", "https://meet.google.com/abc-defg-hij")).toBe(
      "https://board.example.com/meet?call=https%3A%2F%2Fmeet.google.com%2Fabc-defg-hij",
    );
  });

  it("keeps the site's own path", () => {
    expect(frameAddress("http://localhost:8790/team", "https://meet.google.com/abc-defg-hij", "board")).toBe(
      "http://localhost:8790/team/board?call=https%3A%2F%2Fmeet.google.com%2Fabc-defg-hij",
    );
  });
});
