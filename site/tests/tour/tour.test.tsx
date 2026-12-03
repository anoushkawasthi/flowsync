// @vitest-environment jsdom
import { render, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Picture } from "@/components/tour/picture";
import { type Shot, STEPS } from "@/components/tour/story";
import { Tour } from "@/components/tour/tour";

function screenIs(wide: boolean, calm: boolean) {
  window.matchMedia = (media: string) =>
    ({
      media,
      matches: media.includes("reduced-motion") ? calm : wide,
      addEventListener() {},
      removeEventListener() {},
    }) as unknown as MediaQueryList;
}

const scenes = (container: HTMLElement) => [...container.querySelectorAll<HTMLElement>(".story > ol > li")];

beforeEach(() => screenIs(false, false));
afterEach(() => {
  vi.unstubAllGlobals();
});

test("all six scenes are there in order, each with what its picture shows", () => {
  const { container } = render(<Tour />);
  const all = scenes(container);
  expect(all.map((li) => within(li).getByRole("heading", { level: 2 }).textContent)).toEqual([
    "Talk",
    "A decision",
    "Settled",
    "Raised hand",
    "Pull request",
    "Start a meeting",
  ]);
  const [talk, decision, settled, hand, pullRequest, start] = all as HTMLElement[];
  expect(talk?.textContent).toContain("Okay, final karte hain. Sessions Postgres mein, Redis nahi.");
  expect(decision?.textContent).toContain("Final, or just an idea?");
  expect(settled?.querySelector('[data-place="1"] .tag')?.textContent).toBe("Final");
  expect(hand?.textContent).toContain("Goes against a decision from 12 Nov");
  expect(hand?.textContent).not.toContain("Speaking");
  expect(pullRequest?.textContent).toContain("This pull request goes against a decision the team made.");
  expect(pullRequest?.textContent).toContain("The pull request can still be merged.");
  expect(within(start as HTMLElement).getByRole("link", { name: "Start a meeting" })).toBeTruthy();
});

test.each([
  ["a wide screen", true, false, "moving", 1],
  ["a wide screen with reduce motion", true, true, "still", 6],
  ["a narrow screen", false, false, "still", 6],
])("%s gets the %s version", (_, wide, calm, mode, pictures) => {
  screenIs(wide, calm);
  const { container } = render(<Tour />);
  expect(container.querySelector("main.tour")?.getAttribute("data-mode")).toBe(mode);
  expect(container.querySelectorAll(".tour-picture")).toHaveLength(pictures);
  expect(container.querySelectorAll(".pin")).toHaveLength(mode === "moving" ? 1 : 0);
});

test.each([true, false])("every start button leads to the start page, moving: %s", (wide) => {
  screenIs(wide, false);
  const { getAllByRole } = render(<Tour />);
  const links = getAllByRole("link", { name: "Start a meeting" });
  expect(links.length).toBeGreaterThanOrEqual(2);
  for (const link of links) expect(link.getAttribute("href")).toBe("/");
});

test.each([true, false])("it asks the program for nothing, moving: %s", (wide) => {
  const fetch = vi.fn();
  const socket = vi.fn();
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("WebSocket", socket);
  screenIs(wide, false);
  render(<Tour />);
  expect(fetch).not.toHaveBeenCalled();
  expect(socket).not.toHaveBeenCalled();
});

test("a speaker shows up together with all their words, never before them", () => {
  const talk = STEPS[0]?.shot as Shot;
  const lines = (said: number) =>
    [...render(<Picture shot={talk} still={false} said={said} />).container.querySelectorAll(".talk dl > div")].map(
      (line) => [...line.querySelectorAll("dt, dd span")].map((part) => part.classList.contains("unsaid")),
    );
  const [first, second] = lines(0.4);
  expect(first?.every((hidden) => !hidden)).toBe(true);
  expect(second?.every((hidden) => hidden)).toBe(true);
  expect(
    lines(0.6)
      .flat()
      .some((hidden) => hidden),
  ).toBe(false);
});
