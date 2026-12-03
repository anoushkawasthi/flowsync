import type { DecisionId, DecisionRecord } from "@buildberry/contracts";
import type { ReactNode } from "react";
import { Words } from "@/components/shared/title";
import { day } from "@/lib/words";
import { idOf, isGone, type listOf, tiesOf } from "./decisions";

interface Props {
  groups: ReturnType<typeof listOf>;
  all: DecisionRecord[];
  picked: DecisionId | null;
  onPick: (id: DecisionId) => void;
  /** What the picked one opens to in the list itself, where there's no room beside it. */
  children: ReactNode;
}

export function DecisionsList({ groups, all, picked, onPick, children }: Props) {
  return (
    <div className="list">
      {groups.map(({ area, decisions }) => (
        <section key={area}>
          <h2 data-at={`area ${area}`}>{area}</h2>
          <ul>
            {decisions.map((record) => {
              const id = idOf(record);
              return (
                <li key={id} data-at={id}>
                  <Row record={record} all={all} on={id === picked} onPick={() => onPick(id)} />
                  {id === picked && children && <div className="open">{children}</div>}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {groups.length === 0 && <p>No decision has those words.</p>}
    </div>
  );
}

const SHOWN = ["Replaced by", "Conflicts with", "Replaces"];

function Row({
  record,
  all,
  on,
  onPick,
}: {
  record: DecisionRecord;
  all: DecisionRecord[];
  on: boolean;
  onPick: () => void;
}) {
  const { title, decided_at, status } = record.shared;
  const tie = tiesOf(record, all).find(({ word }) => SHOWN.includes(word));
  const look = [isGone(record) && "gone", on && "picked"].filter(Boolean).join(" ");
  return (
    <button type="button" className={look} aria-pressed={on} onClick={onPick}>
      <span className={on ? "t the-title" : "t"}>
        <Words title={{ text: title, out: [] }} />
      </span>
      <span className="when">{day(decided_at)}</span>
      {tie && (
        <span className={tie.word === "Conflicts with" ? "tie bad" : "tie"}>
          {tie.word}: {tie.to[0].shared.title}
        </span>
      )}
      {status === "needs_another_look" && !tie && <span className="tie">Worth another look</span>}
    </button>
  );
}
