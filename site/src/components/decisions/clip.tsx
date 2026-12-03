// The voice of a decision. There's never a player that can't play: without a clip, it says why.

import type { DecisionRecord } from "@buildberry/contracts";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { voiceOf } from "./decisions";

const time = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

/** Seconds that a key moves the voice by. The bar's own steps are too small to notice. */
const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };

const BROKEN = "The voice can’t be opened right now. The words are kept.";

interface Props {
  record: DecisionRecord;
  /** The program can be reached. A clip that couldn't be opened is tried again when it's back. */
  connected: boolean;
  /** Words that are shown with it, told where the voice is. Null while it isn't playing and hasn't been stopped halfway. */
  children?: (at: number | null) => ReactNode;
}

export function Clip({ record, connected, children }: Props) {
  const voice = voiceOf(record);
  return "clip" in voice ? (
    <Player key={`${voice.clip} ${connected}`} src={voice.clip}>
      {children}
    </Player>
  ) : (
    <>
      <p className="no-voice" data-at={voice.why}>
        {voice.why}
      </p>
      {children?.(null)}
    </>
  );
}

function Player({ src, children }: { src: string; children?: Props["children"] }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [broken, setBroken] = useState(false);
  const [length, setLength] = useState(0);
  const [at, setAt] = useState(0);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const follow = () => {
      // Twenty steps a second are enough for the bar and the words.
      if (audio.current) setAt(Math.round(audio.current.currentTime * 20) / 20);
      frame = requestAnimationFrame(follow);
    };
    follow();
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  if (broken) {
    return (
      <>
        <p className="no-voice">{BROKEN}</p>
        {children?.(null)}
      </>
    );
  }
  const toggle = () => {
    const sound = audio.current;
    if (!sound) return;
    if (!sound.paused) return sound.pause();
    // The browser says no when the file can't be played. `onError` tells that too, and a stop right after isn't an error.
    sound.play()?.catch((why: Error) => why.name === "NotSupportedError" && setBroken(true));
  };
  const seek = (to: number) => {
    if (audio.current) audio.current.currentTime = to;
    setAt(to);
  };
  return (
    <>
      <div className={playing ? "player is-playing" : "player"} data-at={src}>
        {/* biome-ignore lint/a11y/useMediaCaption: its words are written under it, or beside it. */}
        <audio
          ref={audio}
          src={src}
          preload="metadata"
          onLoadedMetadata={(event) => setLength(event.currentTarget.duration)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => {
            setPlaying(false);
            seek(0);
          }}
          onError={() => setBroken(true)}
        />
        <button
          className="play"
          type="button"
          aria-label={playing ? "Pause the clip" : "Play the clip"}
          onClick={toggle}
        >
          <Icon name="play" />
          <Icon name="pause" />
        </button>
        <div className="seek">
          <div className="track">
            <i style={{ transform: `scaleX(${length ? Math.min(1, at / length) : 0})` }} />
          </div>
          <input
            type="range"
            aria-label="Where in the clip"
            aria-valuetext={`${time(at)} of ${time(length)}`}
            min={0}
            max={length || 1}
            step={0.05}
            value={at}
            disabled={!length}
            onChange={(event) => seek(Number(event.target.value))}
            onKeyDown={(event) => {
              const by = STEPS[event.key];
              if (!by) return;
              event.preventDefault();
              seek(Math.min(length, Math.max(0, at + by)));
            }}
          />
        </div>
        <span className="time" style={length ? undefined : { visibility: "hidden" }}>
          {time(at)} / {time(length)}
        </span>
      </div>
      {children?.(playing || at > 0 ? at : null)}
    </>
  );
}
