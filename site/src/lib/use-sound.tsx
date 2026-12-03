"use client";

// The page's microphone and speaker. It belongs to no single page, so it stays open from Start to the board.

import { createContext, type ReactNode, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { CLOSED, type Sound, soundAddress, TableSound } from "./sound/table";
import { useLive } from "./use-live";

export type Table = Pick<TableSound, "watch" | "now" | "open" | "close" | "level">;

const NOBODY: Table = {
  watch: () => () => undefined,
  now: () => CLOSED,
  open: async () => false,
  close: () => undefined,
  level: () => 0,
};

/** Without a provider there's no microphone, and it stays closed. */
export const SoundContext = createContext<Table>(NOBODY);

export function SoundProvider({ children }: { children: ReactNode }) {
  const { live } = useLive();
  const page = useRef(live.page);
  useEffect(() => {
    page.current = live.page;
  }, [live.page]);
  const [table] = useState(() => new TableSound(soundAddress, () => page.current));
  useEffect(() => table.close, [table]);
  return <SoundContext value={table}>{children}</SoundContext>;
}

export function useSound(): { sound: Sound; table: Table } {
  const table = useContext(SoundContext);
  return { sound: useSyncExternalStore(table.watch, table.now, () => CLOSED), table };
}
