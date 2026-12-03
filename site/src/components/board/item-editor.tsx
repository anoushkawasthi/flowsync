// What a person can do with one item, opened in its place in the record.

import type { Card, CardChanges, CardId, LinkKind, StepAction, Suggestion } from "@buildberry/contracts";
import Link from "next/link";
import { type CSSProperties, type RefObject, useEffect, useRef, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { PickName } from "@/components/shared/pick-name";
import { useDismiss } from "@/components/shared/use-dismiss";
import { shortId } from "@/lib/connection";
import type { Live } from "@/lib/live";
import { leave } from "@/lib/motion";
import type { AskProgram } from "@/lib/use-live";
import { day } from "@/lib/words";
import { AGENT, nameOf, type Row } from "./scene";

/** What a person can say about two items. The other kinds join reasons and options to what they're about. */
const JOINS = { replaces: "Replaces", depends_on: "Depends on", conflicts_with: "Conflicts with" } as const;
type Join = keyof typeof JOINS;
const isJoin = (kind: LinkKind): kind is Join => kind in JOINS;

interface Props {
  live: Live;
  row: Row;
  rows: Row[];
  /** Its place in the record. A press on it closes the panel by itself. */
  place: RefObject<HTMLElement | null>;
  /** How many places there are for it, above or below its own. */
  room: number;
  up: boolean;
  readOnly: boolean;
  ask: AskProgram;
  onClose: () => void;
}

export function ItemEditor({ live, row, rows, place, room, up, readOnly, ask, onClose }: Props) {
  const inside = live.cards.filter(
    (card) => card.parent === row.card.id && card.kind !== "job" && card.withdrawn === null,
  );
  // A question that has its answer shows the answer, so that's what is changed here.
  const card = row.card.kind === "question" ? (inside.find((one) => one.kind === "decision") ?? row.card) : row.card;
  const panel = useRef<HTMLDivElement>(null);
  const step = (...actions: [StepAction, ...StepAction[]]) => ask({ type: "step_request", by: null, actions });
  const change = (changes: CardChanges, which: CardId = card.id) => step({ op: "change", card: which, changes });

  useEffect(() => panel.current?.focus({ preventScroll: true }), []);
  useDismiss(place, onClose);

  const there = card.withdrawn === null;
  const options = inside.filter((one) => one.kind === "option" || one.kind === "idea");
  return (
    <div
      className={`float editor${up ? " upwards" : ""}`}
      style={{ "--room": room } as CSSProperties}
      ref={panel}
      tabIndex={-1}
      role="dialog"
      aria-label={`Number ${row.number}`}
    >
      <button className="close" type="button" aria-label="Close" onClick={onClose}>
        <Icon name="x" />
      </button>
      {!readOnly && there && row.suggestion && <Suggested suggestion={row.suggestion} ask={ask} />}
      {!readOnly && there && <Text card={card} onSave={(text) => change({ text })} />}
      {card.record && (
        <Link className="link" href={`/decision?id=${encodeURIComponent(card.record)}`} onClick={() => leave("board")}>
          Open the decision
        </Link>
      )}
      {!readOnly && there && options.length > 0 && card.kind === "question" && (
        <section>
          <h3>Possible answers</h3>
          <ul className="choices">
            {options.map((option) => (
              <li key={option.id}>
                {option.text}
                <button
                  className="chip"
                  type="button"
                  onClick={() => change({ kind: "decision", status: "final" }, option.id)}
                >
                  Make final
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!readOnly && there && (
        <section>
          <h3>Who looks after it</h3>
          <PickName
            people={live.meeting?.people ?? []}
            value={card.owner}
            onPick={(owner) => change({ owner: owner === card.owner ? null : owner })}
          />
        </section>
      )}
      {!readOnly && there && card.kind === "job" && (
        <label className="due">
          <h3>Done by</h3>
          <input type="date" value={card.due ?? ""} onChange={(event) => change({ due: event.target.value || null })} />
        </label>
      )}
      <Joined live={live} card={card} rows={rows} readOnly={readOnly || !there} step={step} />
      <Said live={live} cards={[card, ...options]} />
      {card.withdrawn !== null && <p className="why">Taken off: {card.withdrawn}</p>}
      {!readOnly && there && (
        <div className="set">
          {(card.kind === "idea" || card.kind === "option") && (
            <button className="btn" type="button" onClick={() => change({ kind: "decision", status: "final" })}>
              Make final
            </button>
          )}
          {(card.kind === "job" || card.kind === "question") && (
            <button
              className="btn"
              type="button"
              onClick={() => change({ status: card.status === "done" ? "open" : "done" })}
            >
              {card.status === "done" ? "Open again" : "Mark as done"}
            </button>
          )}
          <button
            className="btn"
            type="button"
            onClick={() => {
              step({ op: "withdraw", target: card.id, why: "Not needed" });
              onClose();
            }}
          >
            Take off the board
          </button>
        </div>
      )}
    </div>
  );
}

function Text({ card, onSave }: { card: Card; onSave: (text: string) => void }) {
  const [text, setText] = useState(card.text);
  const changed = text.trim() !== "" && text.trim() !== card.text;
  const save = () => changed && onSave(text.trim());
  // Somebody else's change comes in, unless this one is being written.
  useEffect(() => setText(card.text), [card.text]);
  return (
    <div className="text">
      <textarea
        aria-label="What it says"
        rows={2}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          save();
        }}
      />
      {changed && (
        <button className="btn y" type="button" onClick={save}>
          Save
        </button>
      )}
    </div>
  );
}

/** What the agent would change on an item that a person has edited. */
function Suggested({ suggestion, ask }: { suggestion: Suggestion; ask: AskProgram }) {
  const answer = (take: boolean) => ask({ type: "answer_suggestion", by: null, suggestion: suggestion.id, take });
  return (
    <section className="suggested">
      <p>
        {AGENT} would {inWords(suggestion.action)}
      </p>
      <div className="set">
        <button className="btn k" type="button" onClick={() => answer(true)}>
          Do it
        </button>
        <button className="btn c" type="button" onClick={() => answer(false)}>
          Leave it
        </button>
      </div>
    </section>
  );
}

export function inWords(action: StepAction): string {
  if (action.op === "withdraw") return `take this off: ${action.why}`;
  if (action.op === "link") return "join this to another item";
  if (action.op !== "change") return "change this";
  const { text, owner, due, status, kind } = action.changes;
  const parts = [
    text && `call it “${text}”`,
    owner !== undefined && (owner ? `give it to ${owner}` : "leave it without an owner"),
    due !== undefined && (due ? `move it to ${day(`${due}T00:00:00+00:00`)}` : "take its date away"),
    kind === "decision"
      ? "make it final"
      : status && `mark it as ${status === "needs_another_look" ? "worth another look" : status}`,
  ];
  return parts.filter(Boolean).join(", and ") || "change this";
}

interface JoinedProps {
  live: Live;
  card: Card;
  rows: Row[];
  readOnly: boolean;
  step: (...actions: [StepAction, ...StepAction[]]) => void;
}

function Joined({ live, card, rows, readOnly, step }: JoinedProps) {
  const [kind, setKind] = useState<Join>("depends_on");
  const links = live.links.filter((link) => link.source === card.id && link.withdrawn === null && isJoin(link.kind));
  const others = rows.filter((row) => row.card.id !== card.id && row.card.id !== card.parent && !row.gone);
  const there = (id: CardId) => links.some((link) => link.target === id && link.kind === kind);
  const target = (row: Row) =>
    live.cards.find((one) => one.parent === row.card.id && one.kind === "decision" && one.withdrawn === null) ??
    row.card;
  if (links.length === 0 && (readOnly || others.length === 0)) return null;
  const join = (row: Row) => {
    const other = target(row);
    const link: StepAction = { op: "link", link: `link-${shortId()}`, kind, source: card.id, target: other.id };
    if (kind === "replaces" && other.kind === "decision") {
      step(link, { op: "change", card: other.id, changes: { status: "replaced" } });
    } else step(link);
  };
  return (
    <section>
      <h3>Joined to</h3>
      <ul className="choices">
        {links.map((link) => (
          <li key={link.id}>
            {isJoin(link.kind) && JOINS[link.kind]}: {live.cards.find((one) => one.id === link.target)?.text}
            {!readOnly && (
              <button
                className="close"
                type="button"
                aria-label="Take this link away"
                onClick={() => step({ op: "withdraw", target: link.id, why: "Not needed" })}
              >
                <Icon name="x" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && others.length > 0 && (
        <div className="join">
          <select aria-label="How it's joined" value={kind} onChange={(event) => setKind(event.target.value as Join)}>
            {Object.entries(JOINS).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
          <select
            aria-label="Which item"
            value=""
            onChange={(event) => {
              const row = others.find((one) => String(one.number) === event.target.value);
              if (row) join(row);
            }}
          >
            <option value="">Choose an item</option>
            {others.map((row) => (
              <option key={row.number} value={row.number} disabled={there(target(row).id)}>
                {row.number} {row.title.text}
              </option>
            ))}
          </select>
        </div>
      )}
    </section>
  );
}

/** The words it came from, as they were heard. */
function Said({ live, cards }: { live: Live; cards: Card[] }) {
  const ids = new Set(cards.flatMap((card) => card.lines));
  const lines = live.lines.filter((line) => ids.has(line.id));
  if (lines.length === 0) return null;
  return (
    <section>
      <h3>What was said</h3>
      <dl className="said">
        {lines.map((line) => (
          <div key={line.id}>
            <dt>{nameOf(live, line.speaker)}</dt>
            <dd>{line.text}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
