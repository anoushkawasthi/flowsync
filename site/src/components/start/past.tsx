import type { Meeting, Snapshot } from "@buildberry/contracts";
import Link from "next/link";
import { sceneOf } from "@/components/board/scene";
import { saved } from "@/lib/live";
import { leave } from "@/lib/motion";
import { useSaved } from "@/lib/use-live";
import { count, when } from "@/lib/words";

/** What came of a meeting is read for the newest ones only. */
const SUMS = 12;

export function Past({ meetings, failed }: { meetings: Meeting[] | undefined; failed: boolean }) {
  return (
    <>
      <h2>Past meetings</h2>
      {meetings?.length === 0 && <p className="none">They’re kept here, newest first.</p>}
      {!meetings && failed && <p className="none">They can’t be read right now.</p>}
      {meetings?.map((meeting, i) => (
        <Link
          key={meeting.id}
          className="trip"
          href={`/board?meeting=${encodeURIComponent(meeting.id)}`}
          onClick={() => leave("start")}
        >
          <b>{meeting.title}</b>
          <span>{when(meeting)}</span>
          {i < SUMS && <Sum meeting={meeting} />}
        </Link>
      ))}
    </>
  );
}

/** "2 final, 1 idea, 1 open" */
function Sum({ meeting }: { meeting: Meeting }) {
  const { value } = useSaved<Snapshot>(`/api/meetings/${encodeURIComponent(meeting.id)}`);
  return <span className="c">{value && sumOf(value)}</span>;
}

export function sumOf(meeting: Snapshot): string {
  const { point } = sceneOf(saved(meeting));
  if (point.kind !== "sum") return "";
  const parts = [
    point.final && `${point.final} final`,
    point.ideas && count(point.ideas, "idea"),
    point.open && `${point.open} open`,
  ];
  return parts.filter(Boolean).join(", ") || "Nothing was decided";
}
