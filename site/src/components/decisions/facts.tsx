import type { DecisionRecord } from "@buildberry/contracts";
import Link from "next/link";
import { type ReactNode, useCallback, useRef, useState } from "react";
import { PickName } from "@/components/shared/pick-name";
import { useDismiss } from "@/components/shared/use-dismiss";
import type { Live } from "@/lib/live";
import type { AskProgram } from "@/lib/use-live";
import { clock, day } from "@/lib/words";
import { fileName, historyOf, holdsWhile, idOf, tiesOf } from "./decisions";
import { hrefOf } from "./panel";

interface Props {
  record: DecisionRecord;
  all: DecisionRecord[];
  live: Live;
  ask: AskProgram;
}

/** What's known about a decision. What isn't known has no line. */
export function Facts({ record, all, live, ask }: Props) {
  const { rejected, conditions, covers } = record.shared;
  const files = covers.files.map(fileName);
  const areas = covers.areas.join(", ");
  return (
    <dl className="facts">
      {rejected.length > 0 && (
        <Fact name="Not chosen">
          {rejected.map(({ option, why }) => (
            <span key={option} className="one-of">
              <del>{option}</del>
              {why && <small>{why}</small>}
            </span>
          ))}
        </Fact>
      )}
      {conditions.length > 0 && (
        <Fact name="Holds while">
          {conditions.map(({ text }) => (
            <span key={text} className="one-of">
              {holdsWhile(text)}
            </span>
          ))}
        </Fact>
      )}
      <Fact name="Owner">
        <Owner record={record} live={live} ask={ask} />
      </Fact>
      {tiesOf(record, all).map(({ word, to }) => (
        <Fact key={word} name={word}>
          {to.map((other) => (
            <span key={idOf(other)} className="one-of">
              <Link className="link" href={hrefOf(other)}>
                {other.shared.title}
              </Link>
              <small>{day(other.shared.decided_at)}</small>
            </span>
          ))}
        </Fact>
      ))}
      {(files.length > 0 || areas) && (
        <Fact name="Covers">
          {files.length > 0 ? files.join(", ") : areas}
          {files.length > 0 && areas && <small>{areas}</small>}
        </Fact>
      )}
      <Fact name="History">
        <span className="h">
          {historyOf(record, all).map(({ what, when }) => (
            <span key={what} className="one-of">
              {day(when)}, {clock(when)} {what}
            </span>
          ))}
        </span>
      </Fact>
    </dl>
  );
}

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div data-at={`fact ${name}`}>
    <dt>{name}</dt>
    <dd>{children}</dd>
  </div>
);

/** It can be changed as long as the decision's meeting is the one on the board. After that it's only told. */
function Owner({ record, live, ask }: Omit<Props, "all">) {
  const [open, setOpen] = useState(false);
  const here = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(here, close);
  const { shared, private: own } = record;
  const card =
    live.connected && live.meeting !== null && live.meeting.id === shared.meeting_id
      ? live.cards.find((one) => one.record === shared.id && one.withdrawn === null)
      : undefined;
  // The card has it at once, and the record a moment later.
  const owner = card ? card.owner : own.owner;
  if (!card) return owner ?? "No owner";
  const choose = (name: string) => {
    ask({
      type: "step_request",
      by: null,
      actions: [{ op: "change", card: card.id, changes: { owner: name === owner ? null : name } }],
    });
    setOpen(false);
  };
  return (
    <div ref={here} className="owner">
      <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
        {owner ?? "No owner yet, choose one"}
      </button>
      {open && <PickName people={live.meeting?.people ?? []} value={owner} onPick={choose} />}
    </div>
  );
}
