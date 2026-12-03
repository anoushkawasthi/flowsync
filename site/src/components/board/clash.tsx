// "Replace, keep both, or cancel?": the older decision and the new one side by side, and the three answers.

import type { ConflictChoice } from "@buildberry/contracts";
import Link from "next/link";
import { Words } from "@/components/shared/title";
import { leave } from "@/lib/motion";
import type { AskProgram } from "@/lib/use-live";
import type { Side, Slot } from "./scene";

const CHOICES: [ConflictChoice, string][] = [
  ["replace", "Replace"],
  ["keep_both", "Keep both"],
  ["cancel", "Cancel"],
];

interface Props {
  slot: Extract<Slot, { kind: "clash" }>;
  ask: AskProgram;
  onAnswered: () => void;
}

export function ClashAsk({ slot, ask, onAnswered }: Props) {
  return (
    <>
      <p className="rule">{slot.rule}</p>
      <ul className="pair" aria-label="The two decisions">
        {slot.was.map((older) => (
          <SideView key={older.record} side={older} className="was" />
        ))}
        <SideView side={slot.now} className="now" />
      </ul>
      <p className="q">Replace, keep both, or cancel?</p>
      <div className="set">
        {CHOICES.map(([answer, name]) => (
          <button
            key={answer}
            className={`btn ${answer === "replace" ? "k" : "c"}`}
            type="button"
            disabled={slot.off}
            onClick={() => {
              ask({ type: "answer_conflict", by: null, question: slot.question.id, answer });
              onAnswered();
            }}
          >
            {name}
          </button>
        ))}
      </div>
    </>
  );
}

/** One decision. It opens its own page once it has a record. */
function SideView({ side, className }: { side: Side; className: string }) {
  const inside = (
    <>
      <small>{side.label}</small>
      <b>
        <Words title={{ text: side.title, out: [] }} />
      </b>
    </>
  );
  return (
    <li className={className}>
      {side.record ? (
        <Link className="box" href={`/decision?id=${encodeURIComponent(side.record)}`} onClick={() => leave("board")}>
          {inside}
        </Link>
      ) : (
        <span className="box">{inside}</span>
      )}
    </li>
  );
}
