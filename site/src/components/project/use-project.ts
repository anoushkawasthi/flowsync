import type { DecisionRecord } from "@buildberry/contracts";
import { useEffect, useRef, useState } from "react";
import type { Live } from "@/lib/live";
import { useSaved } from "@/lib/use-live";

export interface ProjectJob {
  id: string;
  text: string;
  due: string | null;
  done: boolean;
  meeting: string;
  meeting_title: string;
  card: string;
}

export interface Person {
  name: string | null;
  jobs: ProjectJob[];
}

export const AT_MOST_MS = 3_000;
const AGAIN_MS = 5_000;
const QUIET_MS = 15_000;

const changesOf = (live: Live) =>
  JSON.stringify([
    live.connected,
    live.meeting?.id,
    live.meeting?.length,
    live.cards
      .filter((card) => card.kind === "job" || card.record)
      .map((card) => [card.id, card.kind, card.text, card.status, card.owner, card.due, card.record, card.withdrawn]),
  ]);

function useAgain(live: Live, failed: boolean): number {
  const changes = changesOf(live);
  const [again, setAgain] = useState(0);
  const seen = useRef(changes);
  const last = useRef(0);

  useEffect(() => {
    if (changes === seen.current) return;
    const timer = setTimeout(
      () => {
        seen.current = changes;
        last.current = performance.now();
        setAgain((before) => before + 1);
      },
      Math.max(0, last.current + AT_MOST_MS - performance.now()),
    );
    return () => clearTimeout(timer);
  }, [changes]);

  useEffect(() => {
    const back = () => document.visibilityState === "visible" && setAgain((before) => before + 1);
    document.addEventListener("visibilitychange", back);
    const timer = setInterval(back, QUIET_MS);
    return () => {
      document.removeEventListener("visibilitychange", back);
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!failed) return;
    const timer = setInterval(() => setAgain((before) => before + 1), AGAIN_MS);
    return () => clearInterval(timer);
  }, [failed]);

  return again;
}

export function useProject(live: Live) {
  const [failed, setFailed] = useState(false);
  const again = useAgain(live, failed);
  const people = useSaved<Person[]>("/api/project/jobs", again);
  const records = useSaved<DecisionRecord[]>("/api/decisions", again);
  const nowFailed = people.failed || records.failed;
  if (nowFailed !== failed) setFailed(nowFailed);
  return { people: people.value, records: records.value, failed: nowFailed };
}
