import { describe, expect, it } from "vitest";
import { callLink, hasButton } from "../src/core/call";

const CALL = "https://meet.google.com/abc-defg-hij";

describe("the call's link", () => {
  it.each([
    ["https://meet.google.com/abc-defg-hij", CALL],
    ["https://meet.google.com/abc-defg-hij?authuser=1", CALL],
    ["https://meet.google.com/abc-defg-hij?pli=1&authuser=2#x", CALL],
    ["https://meet.google.com/abc-defg-hij/", CALL],
    ["https://meet.google.com/u/1/abc-defg-hij", CALL],
    ["https://meet.google.com/_meet/abc-defg-hij?hs=187", CALL],
    ["https://meet.google.com/u/0/_meet/abc-defg-hij", CALL],
    ["https://meet.google.com/ABC-DEFG-HIJ", CALL],
  ])("%s", (address, link) => {
    expect(callLink(address)).toBe(link);
  });

  it.each([
    "https://meet.google.com/",
    "https://meet.google.com/landing",
    "https://meet.google.com/new",
    "https://meet.google.com/lookup/abc",
    "https://meet.google.com/abc-defg-hij/extra",
    "https://meet.google.com/abcd-efg-hij",
    "https://meet.google.com/u/x/abc-defg-hij",
    "http://meet.google.com/abc-defg-hij",
    "https://meet.google.com.evil.example/abc-defg-hij",
    "https://evil.example/abc-defg-hij",
    "not an address",
  ])("none in %s", (address) => {
    expect(callLink(address)).toBeNull();
    expect(hasButton(address)).toBe(false);
  });

  it("gives a button on a call and in the room before it, which have the same address", () => {
    expect(hasButton("https://meet.google.com/abc-defg-hij?authuser=0")).toBe(true);
  });
});
