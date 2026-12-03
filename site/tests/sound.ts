// A microphone that does what the test says.

import { act } from "@testing-library/react";
import { vi } from "vitest";
import { CLOSED, type Sound, type SoundProblem } from "@/lib/sound/table";
import type { Table } from "@/lib/use-sound";

export const OPEN: Sound = { ...CLOSED, state: "open" };
export const closed = (because: SoundProblem["because"], message: string): Sound => ({
  ...CLOSED,
  problem: { because, message },
});

/** `answers` is what each opening comes to, one after the other. After that it opens. */
export function pretendTable(now: Sound = CLOSED, answers: Sound[] = []) {
  const watchers = new Set<() => void>();
  const show = (sound: Sound) => {
    now = sound;
    for (const changed of watchers) changed();
  };
  const table = {
    watch: (changed: () => void) => {
      watchers.add(changed);
      return () => void watchers.delete(changed);
    },
    now: () => now,
    level: () => 0.5,
    open: vi.fn(async (_: { takeOver?: boolean } = {}) => {
      const next = answers.shift() ?? OPEN;
      act(() => show(next));
      return next.state === "open";
    }),
    close: vi.fn(() => act(() => show(CLOSED))),
  } satisfies Table;
  return { table, show: (sound: Sound) => act(() => show(sound)) };
}
