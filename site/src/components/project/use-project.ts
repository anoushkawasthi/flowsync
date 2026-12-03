import type { DecisionRecord } from "@buildberry/contracts";
import { useEffect, useState } from "react";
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

const AGAIN_MS = 5_000;

function useAgain(failed: boolean): number {
  const [again, setAgain] = useState(0);

  useEffect(() => {
    if (!failed) return;
    const timer = setInterval(() => setAgain((before) => before + 1), AGAIN_MS);
    return () => clearInterval(timer);
  }, [failed]);

  return again;
}

export function useProject() {
  const [failed, setFailed] = useState(false);
  const again = useAgain(failed);
  const people = useSaved<Person[]>("/api/project/jobs", again);
  const records = useSaved<DecisionRecord[]>("/api/decisions", again);
  const nowFailed = people.failed || records.failed;
  if (nowFailed !== failed) setFailed(nowFailed);
  return { people: people.value, records: records.value, failed: nowFailed };
}
