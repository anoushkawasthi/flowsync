// The laptop's speaker: plays what the program sends, and knows how much of it was really heard.

import { type Played, type PlayId, SOUND } from "@buildberry/contracts";
import { withWorklet } from "./worklets";

/** How many plays that are over it can still answer for. */
const REMEMBERED = 50;

export class Speaker {
  /** The latest play. The pieces that come now are its pieces. */
  private coming: PlayId | null = null;
  private readonly told = new Map<PlayId, Played>();
  private closed = false;

  private constructor(
    private readonly player: AudioWorkletNode,
    private readonly tell: (played: Played) => void,
  ) {}

  static async open(tell: (played: Played) => void): Promise<Speaker> {
    const player = await withWorklet("player", SOUND.VOICE_RATE);
    const speaker = new Speaker(player, tell);
    player.port.onmessage = ({ data }) => speaker.heard(data);
    return speaker;
  }

  /** False until the browser lets the page make sound, which can take a press on the page. */
  get on(): boolean {
    return this.player.context.state === "running";
  }

  readonly tick = () => {
    if (!this.on) void this.context.resume();
  };

  play(play: PlayId) {
    this.coming = play;
    this.told.set(play, { type: "played", play, heard_ms: 0, state: "playing" });
    for (const old of [...this.told.keys()].slice(0, -REMEMBERED)) this.told.delete(old);
    this.player.port.postMessage({ kind: "play", play });
  }

  /** The samples of the play that was started last, from a frame of the connection. */
  piece(frame: ArrayBuffer) {
    const samples = new Int16Array(frame, 4);
    this.player.port.postMessage({ kind: "samples", play: this.coming, samples }, [frame]);
  }

  /** All of it is here. */
  all(play: PlayId) {
    this.player.port.postMessage({ kind: "all", play });
  }

  /** Be silent at once. It's answered with how much was heard, also for a play that's over or never arrived. */
  stop(play: PlayId) {
    const told = this.told.get(play);
    if (told?.state === "playing") this.player.port.postMessage({ kind: "stop", play });
    else this.tell(told ?? { type: "played", play, heard_ms: 0, state: "stopped" });
  }

  close() {
    this.closed = true;
    void this.context.close();
  }

  private get context() {
    return this.player.context as AudioContext;
  }

  private heard({ play, heard, state }: { play: PlayId; heard: number; state: Played["state"] }) {
    const ms = Math.floor((heard * 1000) / SOUND.VOICE_RATE);
    // The player is a little ahead of the ear. What it gave out before a stop is still heard.
    const ahead = Math.round((this.context.outputLatency || 0) * 1000);
    const tell = (heard_ms: number) => {
      if (this.closed) return;
      const played: Played = { type: "played", play, heard_ms, state };
      this.told.set(play, played);
      this.tell(played);
    };
    if (state === "playing") tell(Math.max(0, ms - ahead));
    else if (state === "stopped") tell(ms);
    else setTimeout(tell, ahead, ms);
  }
}
