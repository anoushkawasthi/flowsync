import type { DecisionRecord, Meeting } from "@buildberry/contracts";
import { useEffect, useState } from "react";
import { isOn, type Live } from "@/lib/live";
import { useSaved } from "@/lib/use-live";
import { isBeingCut } from "./decisions";

/** The program doesn't tell when a record changes. In a meeting, or while a voice is being cut, that can be any second. */
const SOON_MS = 1_500;
const USUAL_MS = 5_000;

/** Counts up as long as somebody can see the page. */
function useTicks(ms: number): number {
  const [ticks, setTicks] = useState(0);
  useEffect(() => {
    const tick = () => document.visibilityState === "visible" && setTicks((before) => before + 1);
    const timer = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [ms]);
  return ticks;
}

/** What was read last, so the next page that needs it has it at once. */
const kept = new Map<string, unknown>();
export const forget = () => kept.clear();

/** Something saved that is read again and again. It's the same object until something in it is different. */
function useFresh<T>(path: string, again: string): { value: T | undefined; read: boolean; failed: boolean } {
  const { value, failed } = useSaved<T>(path, again);
  const [same, setSame] = useState(() => kept.get(path) as T | undefined);
  if (value !== undefined && value !== same && JSON.stringify(value) !== JSON.stringify(same)) {
    kept.set(path, value);
    setSame(value);
  }
  return { value: same, read: value !== undefined, failed };
}

export interface Decisions {
  records: DecisionRecord[] | undefined;
  /** They're from this page. Until then they can be what an earlier page read, without the newest ones. */
  read: boolean;
  meetings: Meeting[];
  /** The last try to read them didn't work. The next one comes by itself. */
  failed: boolean;
}

export function useDecisions(live: Live): Decisions {
  const [soon, setSoon] = useState(false);
  const ticks = useTicks(soon ? SOON_MS : USUAL_MS);
  const meeting = `${live.connected} ${live.meeting?.id} ${live.meeting?.length}`;
  const { value: records, read, failed } = useFresh<DecisionRecord[]>("/api/decisions", `${meeting} ${ticks}`);
  const { value: meetings } = useFresh<Meeting[]>("/api/meetings", `${meeting} ${failed && ticks}`);
  const next = isOn(live) || (records?.some(isBeingCut) ?? false);
  if (next !== soon) setSoon(next);
  return { records, read, meetings: meetings ?? [], failed };
}
