import type { MeetingId } from "@buildberry/contracts";
import { useState } from "react";
import { useSure } from "./use-sure";

/** Deletes the sound and the clips of a meeting that's over. Its words and decisions stay. */
export function Voices({ meeting, onDeleted }: { meeting: MeetingId; onDeleted: () => void }) {
  const [state, setState] = useState<"there" | "deleting" | "deleted" | "failed">("there");
  const [sure, setSure] = useSure();
  const remove = async () => {
    setSure(false);
    setState("deleting");
    const answer = await fetch(`/api/meetings/${encodeURIComponent(meeting)}/voices`, { method: "DELETE" }).catch(
      () => null,
    );
    setState(answer?.ok ? "deleted" : "failed");
    if (answer?.ok) onDeleted();
  };
  if (state === "deleting") return <span className="tool">Deleting</span>;
  if (state === "deleted") return <span className="tool">Voices deleted</span>;
  return (
    <button
      className={`tool${sure ? " sure" : ""}`}
      type="button"
      onClick={() => (sure ? void remove() : setSure(true))}
    >
      {sure ? "Delete for good?" : state === "failed" ? "Not deleted, try again" : "Delete voices"}
    </button>
  );
}
