// The agent on its way into a call: how far it is, what somebody in the call has to do, and what kept it out.

import { brand, type OnTheWay } from "@buildberry/contracts";
import { AgentBar } from "@/components/board/agent-bar";
import { Icon } from "@/components/shared/icon";
import { Note } from "@/components/shared/note";
import type { Live } from "@/lib/live";
import { inItsBrowser, lookOf, stepsOf } from "./call";
import type { TheCall } from "./use-call";

const AGENT = brand.agent.name;
const nothing = () => undefined;

interface Props {
  way: OnTheWay;
  live: Live;
  call: TheCall;
  onAgain: () => void;
}

export function Way({ way, live, call, onAgain }: Props) {
  const kept = way.state === "problem";
  return (
    <div className="way">
      <AgentBar live={live} look={lookOf(way, live)} readOnly asking={null} ask={nothing} onAsking={nothing} />
      {!kept && (
        <ol className="steps" aria-label="How far it is">
          {stepsOf(way).map((step) => (
            <li key={step.name} className={step.look} aria-current={step.look === "now" ? "step" : undefined}>
              <span className="dot">{step.look === "done" && <Icon name="check" />}</span>
              {step.name}
            </li>
          ))}
        </ol>
      )}
      {way.state === "asking" && (
        <section className="slot wants" key="asking" aria-live="polite">
          <i className="bg" />
          <h2>Let {AGENT} in from your call</h2>
          <p>Meet shows you who wants to join. Press Admit there.</p>
        </section>
      )}
      {kept && (
        <section className="slot wants" key={way.request} role="alert">
          <i className="bg" />
          <h2>{way.said}</h2>
          <p>
            <Note text={way.do} />
          </p>
          <div className="set">
            <button className="btn k" type="button" disabled={call.asking || !live.connected} onClick={onAgain}>
              Try again
            </button>
            {inItsBrowser(way) && <ItsBrowser className="btn c" />}
            <button className="btn g" type="button" onClick={call.back}>
              Go back
            </button>
          </div>
          {call.refused && <p className="wrong">{call.refused}</p>}
        </section>
      )}
      {(way.state === "opening" || way.state === "asking") && (
        <button className="btn stop" type="button" disabled={call.asking || !live.connected} onClick={call.stop}>
          Cancel
        </button>
      )}
    </div>
  );
}

/** The agent's own browser, for whoever wants to sign in or join by hand. */
export function ItsBrowser({ className }: { className: string }) {
  return (
    <a className={className} href="/api/room" target="_blank" rel="noreferrer">
      Open {AGENT}’s browser
    </a>
  );
}
