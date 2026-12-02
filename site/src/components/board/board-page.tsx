"use client";

import type { Snapshot } from "@buildberry/contracts";
import { useRouter, useSearchParams } from "next/navigation";
import { useLayoutEffect, useMemo } from "react";
import { EMPTY, saved } from "@/lib/live";
import { leave } from "@/lib/motion";
import { useLive, useSaved } from "@/lib/use-live";
import { Board } from "./board";

/** `/board` is the meeting that's on, or the last one. `/board?meeting=<id>` is any meeting that was saved. */
export function BoardPage() {
  const router = useRouter();
  const { live, ask } = useLive();
  const wanted = useSearchParams().get("meeting");
  const current = wanted === null || wanted === live.meeting?.id;
  const { value, failed } = useSaved<Snapshot>(
    current || !live.ready ? null : `/api/meetings/${encodeURIComponent(wanted)}`,
    live.connected,
  );
  const past = useMemo(() => (value ? { ...saved(value), connected: live.connected } : EMPTY), [value, live.connected]);

  useLayoutEffect(() => {
    document.documentElement.classList.add("on-board");
    return () => document.documentElement.classList.remove("on-board");
  }, []);

  const toMeetings = () => {
    leave("board");
    router.push("/");
  };
  if (!current && failed && live.connected) {
    return (
      <div className="lost-page">
        <h1>This meeting isn’t here.</h1>
        <button className="btn" type="button" onClick={toMeetings}>
          All meetings
        </button>
      </div>
    );
  }
  // A saved meeting is another board, not the same one with other things on it.
  return current ? (
    <Board key="live" live={live} ask={ask} onLeave={toMeetings} />
  ) : (
    <Board key={wanted} live={past} readOnly ask={() => undefined} onLeave={toMeetings} />
  );
}
