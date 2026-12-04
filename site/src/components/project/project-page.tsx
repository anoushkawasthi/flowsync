"use client";

import type { DecisionRecord } from "@buildberry/contracts";
import Link from "next/link";
import { useMemo } from "react";
import { idOf, oldestFirst, shownOf } from "@/components/decisions/decisions";
import { CANT_REACH } from "@/components/decisions/decisions-page";
import { Moves } from "@/components/decisions/moves";
import { Tag } from "@/components/decisions/panel";
import { Bar } from "@/components/shared/bar";
import { isOn } from "@/lib/live";
import { leave } from "@/lib/motion";
import { useLive } from "@/lib/use-live";
import { count, day } from "@/lib/words";
import { AskBox } from "./ask-box";
import { type Person, type ProjectJob, useProject } from "./use-project";

const NEWEST = 5;

export function ProjectPage() {
  const { live } = useLive();
  const { people, records, failed } = useProject(live);
  const newest = useMemo(
    () =>
      shownOf(records ?? [])
        .sort(oldestFirst)
        .reverse()
        .slice(0, NEWEST),
    [records],
  );
  const things = useMemo(
    () => JSON.stringify([people?.map((one) => one.jobs.map((job) => [job.id, job.done])), newest.map(idOf)]),
    [people, newest],
  );

  return (
    <Moves page="project" className="site" ready={people !== undefined} things={things}>
      <main className="stage project">
        <Bar on="project" />
        <h1>Project</h1>
        {failed && (
          <p className="cant-reach" role="status">
            {CANT_REACH}
          </p>
        )}
        <AskBox records={records} />
        <section className="jobs" aria-labelledby="jobs">
          <h2 id="jobs">Jobs</h2>
          {people?.length === 0 && <NoJobs on={isOn(live)} />}
          {people && people.length > 0 && (
            <div className="people">
              {people.map((person) => (
                <Jobs key={person.name ?? ""} person={person} />
              ))}
            </div>
          )}
        </section>
      </main>
      <aside className="rail side" aria-labelledby="newest">
        <i className="bg" />
        <h2 id="newest">Newest decisions</h2>
        {records && newest.length === 0 && <p className="none">Nothing is final yet.</p>}
        {!records && failed && <p className="none">They can’t be read right now.</p>}
        <div className="newest">
          {newest.map((record) => (
            <Decision key={idOf(record)} record={record} />
          ))}
        </div>
        {newest.length > 0 && (
          <Link className="btn all" href="/decisions" onClick={() => leave("project")}>
            All decisions
          </Link>
        )}
      </aside>
    </Moves>
  );
}

function Jobs({ person }: { person: Person }) {
  const open = person.jobs.filter((job) => !job.done);
  const done = person.jobs.filter((job) => job.done);
  const name = person.name ?? "No name yet";
  return (
    <section className="person" data-at={`person ${name}`}>
      <h3>
        {name}
        <span className={open.length ? "count" : "count none-open"}>
          {open.length ? `${open.length} open` : "Nothing open"}
        </span>
      </h3>
      {open.length > 0 && (
        <ul>
          {open.map((job) => (
            <Job key={job.id} job={job} />
          ))}
        </ul>
      )}
      {done.length > 0 && (
        <details>
          <summary>{count(done.length, "done job")}</summary>
          <ul>
            {done.map((job) => (
              <Job key={job.id} job={job} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function Job({ job }: { job: ProjectJob }) {
  const href = `/board?${new URLSearchParams({ meeting: job.meeting, card: job.card })}`;
  return (
    <li data-at={job.id}>
      <Link className={job.done ? "done" : undefined} href={href} onClick={() => leave("project")}>
        <span className="t">{job.text}</span>
        <span className="when">{job.due ? `Due ${day(job.due)}` : "No due date"}</span>
        <span className="from">{job.meeting_title}</span>
      </Link>
    </li>
  );
}

function Decision({ record }: { record: DecisionRecord }) {
  const { id, title, decided_at } = record.shared;
  return (
    <Link
      className="newest-one"
      href={`/decision?id=${encodeURIComponent(id)}`}
      onClick={() => leave("project")}
      data-at={id}
    >
      <b>{title}</b>
      <span className="top">
        <Tag record={record} />
        <span className="when">{day(decided_at)}</span>
      </span>
    </Link>
  );
}

function NoJobs({ on }: { on: boolean }) {
  return (
    <div className="nothing">
      <p>Nobody has a job yet. Jobs given out in a meeting are kept here, by person.</p>
      <Link className="btn" href={on ? "/board" : "/"} onClick={() => leave("project")}>
        {on ? "Open the board" : "Start a meeting"}
      </Link>
    </div>
  );
}
