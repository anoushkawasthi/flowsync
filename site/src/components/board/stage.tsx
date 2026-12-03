// The left side of the board: one large thing, and the block of colour when something needs an answer.

import type { Answer, Feature, FinalChoice } from "@buildberry/contracts";
import { type FormEvent, Fragment, useEffect, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { Words } from "@/components/shared/title";
import type { Live } from "@/lib/live";
import type { AskProgram } from "@/lib/use-live";
import { ClashAsk } from "./clash";
import { AGENT, type Point, type Slot } from "./scene";

/** A long title gets a smaller size, so it stays on the screen. */
const LONG = 56;
const size = (text: string) => (text.length > LONG ? "long" : undefined);

export function PointView({ point }: { point: Point }) {
  switch (point.kind) {
    case "nothing":
      return (
        <section className="point" key={point.id}>
          <h1 className="first">{point.text}</h1>
        </section>
      );
    case "asked":
      return (
        <section className="point" key={point.id}>
          <h1 className="asked">
            <Words title={{ text: point.text, out: [] }} />
          </h1>
        </section>
      );
    case "item":
      return (
        <section className={`point${point.gone ? " gone" : ""}`} key={point.id}>
          <span className="n">{point.number}</span>
          <h1 data-card={point.card} className={size(point.title.text)}>
            <Words title={point.title} />
          </h1>
          {point.notes.length > 0 && <Notes notes={point.notes} />}
        </section>
      );
    case "options":
      return (
        <section className="point" key={point.id}>
          <span className="n">{point.number}</span>
          <h1 data-card={point.id} className="over">
            <Words title={point.title} />
          </h1>
          <ul className="options">
            {point.options.map((option) => (
              <li key={option.card}>
                <strong data-card={option.card}>
                  <Words title={{ text: option.text, out: [] }} />
                </strong>
                {option.notes.map((note) => (
                  <small key={note}>{note}</small>
                ))}
              </li>
            ))}
          </ul>
        </section>
      );
    case "sum":
      return (
        <section className="point" key={point.id}>
          <dl className="sum">
            <div>
              <dt>final</dt>
              <dd>{point.final}</dd>
            </div>
            <div>
              <dt>{point.ideas === 1 ? "idea" : "ideas"}</dt>
              <dd>{point.ideas}</dd>
            </div>
            <div>
              <dt>open</dt>
              <dd>{point.open}</dd>
            </div>
          </dl>
          {point.lost.map((line) => (
            <p className="lost" key={line}>
              {line}
            </p>
          ))}
        </section>
      );
  }
}

/** The newest reasons for it or against it. */
function Notes({ notes }: { notes: string[] }) {
  return (
    <ul className="notes">
      {notes.slice(-2).map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  );
}

interface SlotProps {
  slot: Slot;
  live: Live;
  behind: boolean;
  ask: AskProgram;
  onAnswered: () => void;
  onTyped: (text: string) => void;
  onStopAsking: () => void;
}

const CHOICES: [FinalChoice, string][] = [
  ["final", "Final"],
  ["idea", "Just an idea"],
  ["not_a_decision", "Not a decision"],
];

export function SlotView(props: SlotProps) {
  const { slot } = props;
  const quiet =
    slot.kind === "ask" ||
    slot.kind === "settled" ||
    slot.kind === "clashed" ||
    ((slot.kind === "question" || slot.kind === "clash") && slot.off) ||
    (slot.kind === "answer" && !slot.speaking);
  return (
    <section className={`slot${quiet ? " quiet" : ""}`} aria-live="polite" key={slot.kind}>
      <i className="bg" />
      <SlotInside {...props} />
    </section>
  );
}

function SlotInside({ slot, live, behind, ask, onAnswered, onTyped, onStopAsking }: SlotProps) {
  const has = (feature: Feature) => live.features.includes(feature);
  switch (slot.kind) {
    case "ask":
      return <AskForm aloud={slot.aloud} onTyped={onTyped} onStop={onStopAsking} />;
    case "question":
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <p className="q">Final, or just an idea?</p>
          <div className="set">
            {CHOICES.map(([answer, name]) => (
              <button
                key={answer}
                className={`btn ${answer === "final" ? "y" : "g"}`}
                type="button"
                disabled={slot.off}
                onClick={() => {
                  ask({ type: "answer_final", by: null, question: slot.question.id, answer });
                  onAnswered();
                }}
              >
                {name}
              </button>
            ))}
          </div>
        </>
      );
    case "clash":
      return <ClashAsk slot={slot} ask={ask} onAnswered={onAnswered} />;
    case "settled":
    case "clashed":
      return (
        <>
          <p className="q">{slot.text}</p>
          {slot.undo !== null && (
            <div className="set">
              <button
                className="btn"
                type="button"
                disabled={behind}
                onClick={() => slot.undo !== null && ask({ type: "undo", by: null, step: slot.undo })}
              >
                <Icon name="arrow-u-up-left" />
                Undo
              </button>
            </div>
          )}
        </>
      );
    case "hand":
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <h2 className={size(slot.title.text)}>
            <Words title={slot.title} />
          </h2>
          {has("hand") && (
            <div className="set">
              <button
                className="btn k"
                type="button"
                disabled={behind}
                onClick={() => ask({ type: "call_on_hand", hand: slot.hand.id })}
              >
                Call on {AGENT}
              </button>
              <button
                className="btn c"
                type="button"
                disabled={behind}
                onClick={() => ask({ type: "dismiss_hand", hand: slot.hand.id })}
              >
                Not now
              </button>
            </div>
          )}
        </>
      );
    case "answer":
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <Speech answer={slot.answer} key={slot.answer.id} />
          {slot.from && <p className="from">From {slot.from}</p>}
          {slot.speaking && has("voice") && (
            <div className="set">
              <button
                className="btn k"
                type="button"
                disabled={!live.connected}
                onClick={() => ask({ type: "stop_speaking" })}
              >
                <Icon name="stop" />
                Stop
              </button>
            </div>
          )}
        </>
      );
  }
}

/** About how long a spoken word takes. Used until the program says what was really heard. */
const WORD_MS = 260;

/** Its words can all be read from the start, and fill in as it says them. */
function Speech({ answer }: { answer: Answer }) {
  const words = answer.text.split(/\s+/).filter(Boolean);
  const heard = answer.said.split(/\s+/).filter(Boolean).length;
  const guessing = answer.voice === "speaking" && heard === 0;
  const [guess, setGuess] = useState(0);
  useEffect(() => {
    if (!guessing) return;
    const timer = setInterval(() => setGuess((spoken) => spoken + 1), WORD_MS);
    return () => clearInterval(timer);
  }, [guessing]);
  const spoken = { off: words.length, finished: words.length, waiting: 0, speaking: heard || guess, cut_off: heard };
  return (
    <p className={`speech${answer.text.length > 2 * LONG ? " long" : ""}`}>
      {words.map((word, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: the words of an answer never change.
        <Fragment key={i}>
          <span className={i < spoken[answer.voice] ? undefined : "later"}>{word}</span>{" "}
        </Fragment>
      ))}
    </p>
  );
}

function AskForm({ aloud, onTyped, onStop }: { aloud: boolean; onTyped: (text: string) => void; onStop: () => void }) {
  const [text, setText] = useState("");
  const send = (event: FormEvent) => {
    event.preventDefault();
    if (text.trim()) onTyped(text.trim());
  };
  if (aloud) {
    return (
      <>
        <p className="q">Ask away</p>
        <p className="rule">The next thing you say is the question.</p>
      </>
    );
  }
  return (
    <form className="typing" onSubmit={send} onKeyDown={(event) => event.key === "Escape" && onStop()}>
      <label className="q" htmlFor="question">
        Ask {AGENT}
      </label>
      <div className="set">
        <input
          id="question"
          // biome-ignore lint/a11y/noAutofocus: it opens because the person pressed "Type a question".
          autoFocus
          autoComplete="off"
          placeholder="Why did we turn down WebSocket?"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button className="btn y" type="submit" disabled={!text.trim()}>
          Ask
        </button>
        <button className="btn" type="button" onClick={onStop}>
          Cancel
        </button>
      </div>
    </form>
  );
}
