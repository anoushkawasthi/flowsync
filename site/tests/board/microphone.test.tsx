// @vitest-environment jsdom
import { brand } from "@buildberry/contracts";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Board } from "@/components/board/board";
import { microphoneNote } from "@/components/board/microphone";
import type { Live } from "@/lib/live";
import { CLOSED, type Sound } from "@/lib/sound/table";
import { SoundContext } from "@/lib/use-sound";
import { at, health, play, RECORDS } from "../sample";
import { closed, OPEN, pretendTable } from "../sound";

vi.stubGlobal("fetch", async () => Response.json(Object.values(RECORDS)));
beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => void vi.useRealTimers());

const start: Live = { ...at(60_000), features: ["table"] };
const heard = (sound: Parameters<typeof health>[1]) => play([health(start, sound)], start);
const elsewhere = heard({ state: "connected", microphone: "page-other", level: 0.4 });
const nobody = heard({ state: "off", microphone: null, level: 0 });

const note = (live: Live, sound: Sound) => microphoneNote(live, sound)?.text ?? null;

test("a microphone that works needs no words", () => {
  expect(note(elsewhere, OPEN)).toBeNull();
  expect(note(nobody, { ...OPEN, state: "opening" })).toBeNull();
});

test("what's wrong at the table is said in words", () => {
  expect(note(elsewhere, CLOSED)).toBe("Another page has the microphone.");
  expect(note(elsewhere, closed("taken_over", "Another page took over the microphone."))).toBe(
    "Another page took over the microphone.",
  );
  expect(note(nobody, CLOSED)).toBe("No microphone is open.");
  expect(note({ ...nobody, features: [] }, CLOSED)).toBeNull();
  expect(note(nobody, closed("refused", "Allow the microphone."))).toBe("Allow the microphone.");
  const missing = { because: "missing", message: "Plug one in." } as const;
  expect(note(elsewhere, { ...OPEN, state: "unplugged", problem: missing })).toBe("Plug one in.");
  expect(note(elsewhere, { ...OPEN, canPlay: false })).toContain(`so ${brand.agent.name} can be heard`);
});

test("only a meeting that's on at the table has a microphone of a page", () => {
  const mode = (mode: "meet" | "recording"): Live => ({
    ...elsewhere,
    meeting: start.meeting && { ...start.meeting, mode },
  });
  expect(note(mode("meet"), CLOSED)).toBeNull();
  expect(note(mode("recording"), CLOSED)).toBeNull();
  expect(note(at(Number.POSITIVE_INFINITY), CLOSED)).toBeNull();
});

test("the board takes the microphone over with one press", async () => {
  const { table, show } = pretendTable();
  render(
    <SoundContext value={table}>
      <Board live={elsewhere} ask={() => "request"} onLeave={() => undefined} />
    </SoundContext>,
  );
  expect(screen.queryByRole("button", { name: "Use this one" })).toBeNull();
  act(() => void vi.advanceTimersByTime(3_100));
  await userEvent.click(screen.getByRole("button", { name: "Use this one" }), {
    advanceTimers: vi.advanceTimersByTime,
  });
  expect(table.open).toHaveBeenCalledWith({ takeOver: true });
  expect(screen.queryByRole("button", { name: "Use this one" })).toBeNull();
  show(closed("taken_over", "Another page took over the microphone."));
  act(() => void vi.advanceTimersByTime(3_100));
  expect(screen.getByText("Another page took over the microphone.")).toBeTruthy();
});

test("without a microphone to plug in, it doesn't say that sound is kept", () => {
  const { table, show } = pretendTable();
  render(
    <SoundContext value={table}>
      <Board live={heard({ state: "reconnecting", level: 0 })} ask={() => "request"} onLeave={() => undefined} />
    </SoundContext>,
  );
  expect(screen.getByText("Sound is kept for 60 seconds")).toBeTruthy();
  show({ ...OPEN, state: "unplugged", problem: { because: "missing", message: "Plug one in." } });
  expect(screen.queryByText("Sound is kept for 60 seconds")).toBeNull();
  expect(screen.getByText("Waiting for a microphone")).toBeTruthy();
});

test("the mark moves with the microphone while it listens, and a meter takes over when it can't", async () => {
  const { table } = pretendTable(OPEN);
  let level = 0;
  const board = (live: Live) => (
    <SoundContext value={{ ...table, level: () => level }}>
      <Board live={live} ask={() => "request"} onLeave={() => undefined} />
    </SoundContext>
  );
  const bar = () => Number(document.querySelector(".moving g rect:nth-child(3)")?.getAttribute("height"));
  const { rerender } = render(board(elsewhere));
  await vi.waitFor(() => expect(bar()).toBeLessThan(15));
  level = 1;
  await vi.waitFor(() => expect(bar()).toBeGreaterThan(50));
  expect(document.querySelector(".meter")).toBeNull();
  rerender(board(play([{ type: "agent", at: null, state: "muted" }], elsewhere)));
  expect(document.querySelector(".agent .moving")).toBeNull();
  expect(document.querySelector(".meter")).toBeTruthy();
  rerender(board(play([{ type: "agent", at: null, state: "not_listening" }], elsewhere)));
  expect(document.querySelector(".meter")).toBeNull();
});

test("with less motion, the mark is a still picture of what it does", () => {
  const usual = window.matchMedia;
  window.matchMedia = (media) => ({ ...usual(media), matches: true });
  const frames = vi.spyOn(window, "requestAnimationFrame");
  const board = (live: Live) => <Board live={live} ask={() => "request"} onLeave={() => undefined} />;
  const drawn = () => document.querySelector(".moving")?.innerHTML;
  const { rerender } = render(board(elsewhere));
  const pictures = [drawn()];
  for (const state of ["thinking", "speaking"] as const) {
    rerender(board(play([{ type: "agent", at: null, state }], elsewhere)));
    pictures.push(drawn());
  }
  expect(new Set(pictures).size).toBe(3);
  expect(frames).not.toHaveBeenCalled();
  frames.mockRestore();
  window.matchMedia = usual;
});

test("the voices of a past meeting are deleted with a second press", async () => {
  const asked = vi.fn();
  vi.stubGlobal("fetch", async (path: string, how?: RequestInit) => {
    if (how?.method === "DELETE") {
      asked(path);
      return new Response(null, { status: 204 });
    }
    return Response.json(Object.values(RECORDS));
  });
  const over = { ...at(Number.POSITIVE_INFINITY), features: ["clips" as const] };
  const { rerender } = render(<Board live={over} readOnly ask={() => undefined} onLeave={() => undefined} />);
  const press = (name: string) =>
    userEvent.click(screen.getByRole("button", { name }), { advanceTimers: vi.advanceTimersByTime });
  await press("Delete voices");
  expect(asked).not.toHaveBeenCalled();
  await press("Delete for good?");
  expect(asked).toHaveBeenCalledWith("/api/meetings/meeting-2026-11-30-order-tracking/voices");
  expect(await screen.findByText("Voices deleted")).toBeTruthy();
  rerender(<Board key="2" live={{ ...over, features: [] }} readOnly ask={() => undefined} onLeave={() => undefined} />);
  expect(screen.queryByRole("button", { name: "Delete voices" })).toBeNull();
});
