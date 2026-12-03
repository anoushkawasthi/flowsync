"use client";

// One line to the program for all pages, and what was saved.

import type { DecisionId, DecisionRecord } from "@buildberry/contracts";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { type Asked, Connection } from "./connection";
import { EMPTY, type Live } from "./live";

const address = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/live`;

const LiveContext = createContext<Connection | null>(null);

export function LiveProvider({ children }: { children: ReactNode }) {
  const [connection] = useState(() => new Connection(address));
  useEffect(() => {
    connection.open();
    return connection.close;
  }, [connection]);
  return <LiveContext value={connection}>{children}</LiveContext>;
}

export function useLive(): { live: Live; ask: Connection["ask"] } {
  const connection = useContext(LiveContext);
  if (!connection) throw new Error("useLive needs a LiveProvider around it");
  const live = useSyncExternalStore(connection.watch, connection.now, () => EMPTY);
  return { live, ask: connection.ask };
}

export type AskProgram = (asked: Asked) => void;

async function get<T>(path: string): Promise<T> {
  const answer = await fetch(path);
  if (!answer.ok) throw new Error(`${path}: ${answer.status}`);
  return answer.json();
}

/**
 * Something the program saved, read again whenever `again` changes. `undefined` while it isn't there yet, and what was
 * read last stays until the new one is there. `failed` is true after a try that didn't work.
 */
export function useSaved<T>(path: string | null, again: unknown = null): { value: T | undefined; failed: boolean } {
  const [read, setRead] = useState<{ path: string | null; value?: T; failed: boolean }>({ path: null, failed: false });
  // biome-ignore lint/correctness/useExhaustiveDependencies: `again` is what asks for another read.
  useEffect(() => {
    if (path === null) return;
    let wanted = true;
    get<T>(path).then(
      (value) => wanted && setRead({ path, value, failed: false }),
      () => wanted && setRead((old) => ({ path, value: old.path === path ? old.value : undefined, failed: true })),
    );
    return () => {
      wanted = false;
    };
  }, [path, again]);
  return read.path === path ? { value: read.value, failed: read.failed } : { value: undefined, failed: false };
}

/** Decision records by their ID. They're read again when the board names another one, or when `again` changes. */
export function useRecords(live: Live, again = 0): Record<DecisionId, DecisionRecord> {
  const named = useMemo(() => {
    const ids = [
      live.hand?.record,
      ...live.answers.flatMap((one) => one.records),
      ...live.cards.map((one) => one.record),
    ];
    return [...new Set(ids.filter(Boolean))].sort().join(" ");
  }, [live.hand, live.answers, live.cards]);
  const { value } = useSaved<DecisionRecord[]>(named && live.connected ? "/api/decisions" : null, `${named} ${again}`);
  return useMemo(() => Object.fromEntries((value ?? []).map((one) => [one.shared.id, one])), [value]);
}
