"use client";

import type { Snapshot } from "@buildberry/contracts";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo } from "react";
import { EMPTY, saved } from "@/lib/live";
import { leave } from "@/lib/motion";
import { useLive, useSaved } from "@/lib/use-live";
import { Board } from "./board";

/** `/board` is the meeting that's on, or the last one. `/board?meeting=<id>` is any meeting that was saved. With `&card=<id>`, it opens at that card. */
export function BoardPage() {
  const router = useRouter();
  const { live, ask } = useLive();
  const asked = useSearchParams();
  const wanted = asked.get("meeting");
  const card = asked.get("card");
  const current = wanted === null || wanted === live.meeting?.id;
  const { value, failed } = useSaved<Snapshot>(
    current || !live.ready ? null : `/api/meetings/${encodeURIComponent(wanted)}`,
    live.connected,
  );
  const { connected, features, screens } = live;
  const past = useMemo(
    () =>
      value
        ? {
            ...saved(value),
            connected,
            features: features.filter((one) => one === "clips" || one === "screens"),
            screens,
          }
        : EMPTY,
    [value, connected, features, screens],
  );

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
    <Board key="live" live={live} card={card} ask={ask} onLeave={toMeetings} />
  ) : (
    <Board key={wanted} live={past} card={card} readOnly ask={() => undefined} onLeave={toMeetings} />
  );
}
