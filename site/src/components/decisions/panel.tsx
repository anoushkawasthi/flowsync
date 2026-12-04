import type { DecisionId, DecisionRecord, Meeting } from "@buildberry/contracts";
import Link from "next/link";
import { day } from "@/lib/words";
import { Clip } from "./clip";
import { idOf, meetingOf, tagOf, tiesOf } from "./decisions";

export const hrefOf = (record: DecisionRecord) => `/decision?id=${encodeURIComponent(idOf(record))}`;

export function Tag({ record }: { record: DecisionRecord }) {
  const { look, word } = tagOf(record);
  return (
    <span className={`tag ${look}`} data-at={`tag ${word}`}>
      <i className="bg" />
      <b>{word}</b>
    </span>
  );
}

/** Two decisions that can't both be followed, and nobody has replaced one of them. */
export function Clash({ record, all }: { record: DecisionRecord; all: DecisionRecord[] }) {
  const others = tiesOf(record, all).find((tie) => tie.word === "Conflicts with")?.to ?? [];
  if (others.length === 0) return null;
  const names = others.map((one) => `“${one.shared.title}”`).join(" and ");
  return (
    <p className="clash" data-at="clash">
      It goes against {names}, and {others.length === 1 ? "both" : "all of them"} still hold.
    </p>
  );
}

interface Props {
  record: DecisionRecord;
  all: DecisionRecord[];
  connected: boolean;
}

/** What there is to know about the one that's picked, on a large page. */
export function Panel({
  record,
  all,
  meetings,
  connected,
  onPick,
}: Props & { meetings: Meeting[]; onPick: (id: DecisionId) => void }) {
  const { title, choice, why, decided_at } = record.shared;
  const meeting = meetingOf(record, meetings);
  return (
    <div className="panel" aria-live="polite">
      <div className="top">
        <Tag record={record} />
        <p className="from">{[meeting?.title, day(decided_at)].filter(Boolean).join(", ")}</p>
      </div>
      <h2>{title}</h2>
      <div className="settled">
        <p className="choice">{choice}</p>
        {why && (
          <div className="because">
            <small>Why</small>
            <p>{why}</p>
          </div>
        )}
      </div>
      <Clash record={record} all={all} />
      <Clip key={idOf(record)} record={record} connected={connected} />
      <dl className="ties">
        {tiesOf(record, all).map(({ word, to }) => (
          <div key={word} data-at={`tie ${word}`}>
            <dt>{word}</dt>
            <dd>
              {to.map((other) => (
                <button key={idOf(other)} type="button" onClick={() => onPick(idOf(other))}>
                  {other.shared.title}
                </button>
              ))}
            </dd>
          </div>
        ))}
      </dl>
      <Link className="btn open-it" href={hrefOf(record)}>
        Open the decision
      </Link>
    </div>
  );
}

/** The same, shorter, where it opens in the list. */
export function Opened({ record, all, connected }: Props) {
  return (
    <>
      <p>{record.shared.choice}</p>
      {record.shared.why && <p>{record.shared.why}</p>}
      <Clash record={record} all={all} />
      <Clip record={record} connected={connected} />
      <Link className="link" href={hrefOf(record)}>
        Open the decision
      </Link>
    </>
  );
}
