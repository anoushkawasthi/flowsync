// The laptop's microphone: numbered pieces of 20 ms, also after it was unplugged and put back.

import { SOUND } from "@buildberry/contracts";
import { withWorklet } from "./worklets";

/** 20 ms of time. `frame` is what goes to the program, or null while there's no microphone. */
export interface Piece {
  number: number;
  frame: ArrayBuffer | null;
  /** From 0 for silence to 1 for as loud as it gets, in even steps for the ear. The program counts the same way. */
  level: number;
}

/** Taking noise away also takes some of the speech, which makes it harder to understand for a program. */
const WANTED: MediaStreamConstraints = {
  audio: { echoCancellation: true, noiseSuppression: false, autoGainControl: true, channelCount: 1 },
};
const LOOK_AGAIN_MS = 2_000;

export class Microphone {
  /** False while it's unplugged. */
  here = false;
  private stream: MediaStream | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private looking = false;
  private lookAt = 0;
  private closed = false;

  private constructor(
    private readonly cutter: AudioWorkletNode,
    private readonly changed: () => void,
  ) {}

  /** Ask the person for it if need be. Fails with the browser's own `DOMException` if there's none or they say no. */
  static async open(onPiece: (piece: Piece) => void, onChange: () => void): Promise<Microphone> {
    const stream = await navigator.mediaDevices.getUserMedia(WANTED);
    try {
      const cutter = await withWorklet("cutter", SOUND.MICROPHONE_RATE);
      const microphone = new Microphone(cutter, onChange);
      microphone.use(stream);
      cutter.port.onmessage = ({ data: { number, frame, strength } }) => {
        if (microphone.closed) return;
        const level = strength > 0 ? Math.min(Math.max(1 + Math.log10(strength) / 3, 0), 1) : 0;
        onPiece({ number, frame, level });
      };
      navigator.mediaDevices.addEventListener("devicechange", microphone.look);
      return microphone;
    } catch (problem) {
      for (const track of stream.getTracks()) track.stop();
      throw problem;
    }
  }

  /** Call it now and then: it wakes the sound up if the browser put it to sleep, and looks for a lost microphone. */
  readonly tick = () => {
    if (this.cutter.context.state !== "running") void (this.cutter.context as AudioContext).resume();
    if (!this.here && performance.now() >= this.lookAt) void this.look();
  };

  close() {
    this.closed = true;
    navigator.mediaDevices.removeEventListener("devicechange", this.look);
    this.drop();
    void (this.cutter.context as AudioContext).close();
  }

  private readonly look = async () => {
    if (this.here || this.looking || this.closed) return;
    this.looking = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia(WANTED);
      if (this.closed) for (const track of stream.getTracks()) track.stop();
      else this.use(stream);
    } catch {
      // still gone
    }
    this.looking = false;
    this.lookAt = performance.now() + LOOK_AGAIN_MS;
  };

  private use(stream: MediaStream) {
    this.stream = stream;
    this.source = new MediaStreamAudioSourceNode(this.cutter.context as AudioContext, { mediaStream: stream });
    this.source.connect(this.cutter);
    this.here = true;
    for (const track of stream.getTracks()) {
      track.onended = () => {
        if (this.stream !== stream) return;
        this.drop();
        this.lookAt = 0;
        this.changed();
      };
    }
    this.changed();
  }

  private drop() {
    this.source?.disconnect();
    for (const track of this.stream?.getTracks() ?? []) track.stop();
    this.source = this.stream = null;
    this.here = false;
  }
}
