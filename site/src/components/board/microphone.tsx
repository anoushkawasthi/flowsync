// What the board says about the microphone at the table: how loud it is, and what's wrong with it.

import { useEffect, useRef } from "react";
import { Icon } from "@/components/shared/icon";
import { isOn, type Live } from "@/lib/live";
import type { Sound } from "@/lib/sound/table";
import { useSound } from "@/lib/use-sound";
import { AGENT } from "./scene";
import { useLasting } from "./use-lasting";

export interface MicrophoneNote {
  text: string;
  /** What a press on the button does, and its name. Null if there's nothing to press. */
  act: { name: string; takeOver: boolean } | null;
}

/** What somebody at the table has to know about the microphone, or null while all is well. */
export function microphoneNote(live: Live, sound: Sound): MicrophoneNote | null {
  if (!live.connected || !live.health || !isOn(live) || live.meeting?.mode !== "table") return null;
  // A program that doesn't listen, as when it plays the sample, has no use for one.
  if (!live.features.includes("table")) return null;
  const { problem } = sound;
  switch (sound.state) {
    case "opening":
      return null;
    case "unplugged":
      return problem && { text: problem.message, act: null };
    case "open":
    case "reconnecting":
      return sound.canPlay ? null : { text: `Press anywhere on this page, so ${AGENT} can be heard.`, act: null };
  }
  if (live.health.sound.state !== "off") {
    const text = problem?.because === "taken_over" ? problem.message : "Another page has the microphone.";
    return { text, act: { name: "Use this one", takeOver: true } };
  }
  const own = problem && ["refused", "missing", "unsafe", "failed", "not_valid"].includes(problem.because);
  if (own) return { text: problem.message, act: { name: "Try again", takeOver: false } };
  return { text: "No microphone is open.", act: { name: "Use this one", takeOver: false } };
}

export function MicrophoneLine({ live }: { live: Live }) {
  const { sound, table } = useSound();
  const note = microphoneNote(live, sound);
  // A microphone that's just opening isn't a problem.
  const text = useLasting(note?.text ?? null);
  if (!note || !text) return null;
  const { act } = note;
  return (
    <div className="mic" role="status">
      <Icon name={sound.canPlay ? "microphone" : "speaker-high"} />
      <p>{text}</p>
      {act && (
        <button className="btn" type="button" onClick={() => void table.open({ takeOver: act.takeOver })}>
          {act.name}
        </button>
      )}
    </div>
  );
}

/** How loud it is, from this page's microphone or from the one the program hears. */
export function Level({ live }: { live: Live }) {
  const { sound, table } = useSound();
  const bar = useRef<HTMLElement>(null);
  const own = sound.state === "open";
  const heard = live.health?.sound;
  useEffect(() => {
    if (!own) return;
    let level = 0;
    let frame = 0;
    const look = () => {
      level = Math.max(table.level(), level * 0.92);
      if (bar.current) bar.current.style.transform = `scaleX(${level.toFixed(3)})`;
      frame = requestAnimationFrame(look);
    };
    look();
    return () => cancelAnimationFrame(frame);
  }, [own, table]);
  if (live.agent === "not_listening" || !live.connected || heard?.state !== "connected") return null;
  return (
    <span className="meter" aria-hidden="true">
      <i
        ref={bar}
        className={own ? undefined : "far"}
        style={own ? undefined : { transform: `scaleX(${heard.level})` }}
      />
    </span>
  );
}
