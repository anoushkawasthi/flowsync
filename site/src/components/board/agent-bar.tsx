import type { Feature } from "@buildberry/contracts";
import { useRef } from "react";
import { Icon } from "@/components/shared/icon";
import { Note } from "@/components/shared/note";
import { isOn, type Live } from "@/lib/live";
import type { AskProgram } from "@/lib/use-live";
import { useSound } from "@/lib/use-sound";
import { isDoing, Mark } from "./mark";
import { Level } from "./microphone";
import { AGENT, type AgentLook, type Here } from "./scene";
import { useLasting } from "./use-lasting";

/** A raised hand, or three bars that don't move: it's muted, paused or not there. */
function Resting({ face }: Pick<AgentLook, "face">) {
  return (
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
  );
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
  const doing = useRef<HTMLDivElement>(null);
  // The program only knows that no sound comes. This page knows that there's none to keep.
  const unplugged = useSound().sound.state === "unplugged" && live.health?.sound.state === "reconnecting";
  const under = on && live.connected && unplugged ? "Waiting for a microphone" : look.under;
  return (
    <section className="agent" aria-label={AGENT}>
      <span className="disc">
        {isDoing(look.face) ? <Mark doing={look.face} live={live} beside={doing} /> : <Resting face={look.face} />}
        {look.flag && (
          <span className="flag">
            <Icon name={look.flag} />
          </span>
        )}
      </span>
      <div className="doing" aria-live="polite" ref={doing}>
        <p className="state">{look.word}</p>
        <p className="who">{note ? <Note text={note} /> : under}</p>
      </div>
      {on && !isDoing(look.face) && <Level live={live} />}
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
