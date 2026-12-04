"use client";

import type { DecisionRecord, Snapshot } from "@buildberry/contracts";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo } from "react";
import { recordTitle } from "@/components/board/scene";
import { ScreensOf } from "@/components/screens/screens-of";
import { Bar } from "@/components/shared/bar";
import { Lost } from "@/components/shared/lost";
import { Words } from "@/components/shared/title";
import { type Live, saved } from "@/lib/live";
import { type AskProgram, useLive, useSaved } from "@/lib/use-live";
import { clock, weekday } from "@/lib/words";
import { Clip } from "./clip";
import { idOf, meetingOf, type Said, secondsOf, sheetOf, talkOf, threadOf } from "./decisions";
import { CANT_REACH } from "./decisions-page";
import { Facts } from "./facts";
import { Moves } from "./moves";
import { Clash, Tag } from "./panel";
import { type Decisions, useDecisions } from "./use-decisions";

/** `/decision?id=<id>`. It can be the first page somebody opens, from a link in a pull request or an editor. */
export function DecisionPage() {
  const { live, ask } = useLive();
  const id = useSearchParams().get("id");
  const decisions = useDecisions(live);
  const record = decisions.records?.find((one) => idOf(one) === id);

  if (decisions.read && !record) {
    return <Lost on="decisions" title="This decision isn’t here." back="All decisions" />;
  }
  return <Decision key={id} id={id} record={record} decisions={decisions} live={live} ask={ask} />;
}

interface Props {
  id: string | null;
  record: DecisionRecord | undefined;
  decisions: Decisions;
  live: Live;
  ask: AskProgram;
}

function Decision({ id, record, decisions, live, ask }: Props) {
  const { records = [], meetings, failed } = decisions;
  const meeting = record ? meetingOf(record, meetings) : null;
  const isCurrent = meeting !== null && meeting.id === live.meeting?.id;
  const { value } = useSaved<Snapshot>(
    meeting && !isCurrent ? `/api/meetings/${encodeURIComponent(meeting.id)}` : null,
    live.connected,
  );
  const past = useMemo(() => (value ? saved(value) : null), [value]);
  const talk = record ? talkOf(record, isCurrent ? live : past) : [];
  // Lines of the talk, or an owner on its card, can come without the record changing.
  const things = JSON.stringify([record, talk.length]);
  const thread = record ? threadOf(record) : null;
  const sheet = record ? sheetOf(record) : null;

  return (
    <Moves page={`decision ${id}`} className="site" ready={record !== undefined} things={things}>
      <main className="stage one">
        <Bar on="decisions" />
        {failed && (
          <p className="cant-reach" role="status">
            {CANT_REACH}
          </p>
        )}
        {record && (
          <>
            <p className="crumb">
              <Tag record={record} />
              <span>
                {weekday(record.shared.decided_at)}, {clock(record.shared.decided_at)}
                {meeting && `, in ${meeting.title}`}
              </span>
            </p>
            <h1 className={record.shared.title.length > 44 ? "the-title long" : "the-title"}>
              <Words title={recordTitle(record)} />
            </h1>
            <div className="why">
              <p className="choice">{record.shared.choice}</p>
              {record.shared.why && <p>{record.shared.why}</p>}
            </div>
            <Clash record={record} all={records} />
            <section className="slot quiet">
              <i className="bg" />
              {thread ? (
                <>
                  <h2>Decided in Slack</h2>
                  <p className="no-voice">
                    It was written in a thread, not said aloud.{" "}
                    <a className="link" href={thread} target="_blank" rel="noopener noreferrer">
                      Open the thread
                    </a>
                  </p>
                </>
              ) : sheet ? (
                <>
                  <h2>Written in the team’s sheet</h2>
                  <p className="no-voice">
                    It was typed there, not said aloud.{" "}
                    <a className="link" href={sheet} target="_blank" rel="noopener noreferrer">
                      Open the sheet
                    </a>
                  </p>
                </>
              ) : (
                <>
                  <h2>{record.private.moment ? "Hear it being decided" : "How it was decided"}</h2>
                  <Clip record={record} connected={live.connected}>
                    {(at) => talk.length > 0 && <Talk record={record} talk={talk} at={at} />}
                  </Clip>
                </>
              )}
            </section>
            <ScreensOf
              record={record}
              meeting={meeting?.id ?? null}
              cards={isCurrent ? live.cards : (past?.cards ?? [])}
              live={live}
            />
            <After record={record} meeting={meeting?.id ?? null} />
          </>
        )}
      </main>
      <aside className="rail side" aria-label="About this decision">
        <i className="bg" />
        {record && <Facts record={record} all={records} live={live} ask={ask} />}
      </aside>
    </Moves>
  );
}

function After({ record, meeting }: { record: DecisionRecord; meeting: string | null }) {
  const by = record.shared.status !== "idea" && record.private.confirmed_by;
  if (!by && !meeting) return null;
  return (
    <p className="after">
      {by && `${by} made it final. `}
      {meeting && (
        <Link className="link" href={`/board?meeting=${encodeURIComponent(meeting)}`}>
          Open the meeting
        </Link>
      )}
    </p>
  );
}

/** What was said. While the voice plays, its words fill in as they're said. */
function Talk({ record, talk, at }: { record: DecisionRecord; talk: Said[]; at: number | null }) {
  return (
    <dl className="lines">
      {talk.map(({ id, who, before, key, after, start, end }) => {
        const parts = [before, key, after].map((text) => text.split(/\s+/).filter(Boolean));
        const said = parts.flatMap((words, part) => words.map((word) => ({ word, isKey: part === 1 })));
        const seconds = secondsOf(record, start, end, said.length);
        return (
          <div key={id} className={key ? "key" : undefined} data-at={`line ${id}`}>
            <dt>{who}</dt>
            <dd>
              {said.map(({ word, isKey }, i) => (
                <span
                  // biome-ignore lint/suspicious/noArrayIndexKey: a line's words have no other name than their place.
                  key={`${i} ${word}`}
                  className={[isKey && "exact", at !== null && seconds && seconds[i] > at && "later"]
                    .filter(Boolean)
                    .join(" ")}
                >
                  {word}{" "}
                </span>
              ))}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
