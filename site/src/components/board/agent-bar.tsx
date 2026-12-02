import type { Feature } from "@buildberry/contracts";
import { useEffect, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { isOn, type Live } from "@/lib/live";
import type { AskProgram } from "@/lib/use-live";
import { AGENT, type AgentLook, type Here } from "./scene";

/** The agent's mark: three bars that show what it's doing, or a raised hand. */
function Disc({ face, flag }: Pick<AgentLook, "face" | "flag">) {
  return (
    <span className="disc">
      <span className={`face ${face}`}>
        {face === "hand" ? (
          <Icon name="hand-palm" />
        ) : (
          <>
            <b />
            <b />
            <b />
          </>
        )}
      </span>
      {flag && (
        <span className="flag">
          <Icon name={flag} />
        </span>
      )}
    </span>
  );
}

/** How long something has to be wrong before it's said. A microphone that's just opening isn't. */
const WRONG_MS = 3_000;

function useLasting(note: string | null): string | null {
  const [lasting, setLasting] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setLasting(note), note === null ? 0 : WRONG_MS);
    return () => clearTimeout(timer);
  }, [note]);
  return note === null ? null : lasting;
}

interface Props {
  live: Live;
  look: AgentLook;
  /** Nothing can be asked of a meeting that's only shown. */
  readOnly: boolean;
  asking: Here["asking"];
  ask: AskProgram;
  onAsking: (how: Here["asking"]) => void;
}

export function AgentBar({ live, look, readOnly, asking, ask, onAsking }: Props) {
  const has = (feature: Feature) => live.features.includes(feature);
  const note = useLasting(look.note);
  const speaking = look.face === "speaking";
  const on = isOn(live) && !readOnly;
  return (
    <section className="agent" aria-label={AGENT}>
      <Disc face={look.face} flag={look.flag} />
      <div className="doing" aria-live="polite">
        <p className="state">{look.word}</p>
        <p className="who">{note ?? look.under}</p>
      </div>
      {on && live.agent === "not_listening" && (
        <div className="acts">
          <button
            className="btn y"
            type="button"
            disabled={!live.connected}
            onClick={() => ask({ type: "pause", on: false })}
          >
            <Icon name="play" />
            Resume
          </button>
        </div>
      )}
      {on && live.agent !== "not_listening" && (
        <div className="acts">
          {has("ask") && !speaking && (
            <span className="pair">
              <button
                className="btn"
                type="button"
                disabled={look.behind}
                aria-pressed={asking === "aloud"}
                onClick={() => {
                  ask({ type: "ask", text: null });
                  onAsking("aloud");
                }}
              >
                <Icon name="microphone" />
                Ask
              </button>
              <button
                className="btn"
                type="button"
                disabled={look.behind}
                aria-label="Type a question"
                title="Type a question"
                aria-pressed={asking === "typing"}
                onClick={() => onAsking(asking === "typing" ? null : "typing")}
              >
                <Icon name="keyboard" />
              </button>
            </span>
          )}
          {has("voice") && (
            <button
              className="btn"
              type="button"
              disabled={!live.connected}
              onClick={() => ask({ type: "mute", on: !live.muted })}
            >
              <Icon name={live.muted ? "speaker-high" : "speaker-slash"} />
              {live.muted ? "Unmute" : "Mute"}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
