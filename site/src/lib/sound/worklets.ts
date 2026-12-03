// What runs on the browser's sound thread. It's text, because that thread loads its own files, and as text it needs
// no file beside the site's and no build step.

import { SOUND } from "@buildberry/contracts";

const samplesIn = (rate: number) => (rate * SOUND.PIECE_MS) / 1000;

/**
 * Cuts the microphone's sound into pieces and numbers them. The numbers also go on while there's no microphone, so a
 * stretch without one keeps its length.
 */
const CUTTER = `
const PIECE = ${samplesIn(SOUND.MICROPHONE_RATE)};

registerProcessor("cutter", class extends AudioWorkletProcessor {
  number = 0;
  start() {
    this.frame = new ArrayBuffer(4 + PIECE * 2);
    this.samples = new Int16Array(this.frame, 4);
    this.filled = 0;
    this.squares = 0;
    this.whole = true;
  }
  constructor() {
    super();
    this.start();
  }
  process([input], [output]) {
    const sound = input[0];
    for (let i = 0; i < output[0].length; i++) {
      if (sound) {
        const one = Math.max(-1, Math.min(1, sound[i]));
        this.samples[this.filled] = Math.round(one * 32767);
        this.squares += one * one;
      } else {
        this.whole = false;
      }
      this.filled += 1;
      if (this.filled === PIECE) this.send();
    }
    return true;
  }
  send() {
    const { frame, number } = this;
    if (this.whole) {
      new DataView(frame).setUint32(0, number, true);
      this.port.postMessage({ number, frame, strength: Math.sqrt(this.squares / PIECE) }, [frame]);
    } else {
      this.port.postMessage({ number, frame: null, strength: 0 });
    }
    this.number += 1;
    this.start();
  }
});
`;

/**
 * Plays one stretch of sound after the other, and counts what was played. A stretch begins when a little of it is here,
 * so that a piece that comes late isn't heard.
 */
const PLAYER = `
const AHEAD = ${samplesIn(SOUND.VOICE_RATE) * 6};
const TELL_EVERY = ${samplesIn(SOUND.VOICE_RATE) * 10};

registerProcessor("player", class extends AudioWorkletProcessor {
  plays = [];
  constructor() {
    super();
    this.port.onmessage = ({ data }) => this.take(data);
  }
  take({ kind, play, samples }) {
    if (kind === "play") {
      this.plays.push({ play, parts: [], at: 0, here: 0, heard: 0, told: 0, all: false, on: false, stop: false });
      return;
    }
    const one = this.plays.find((each) => each.play === play);
    if (!one) return;
    if (kind === "samples") {
      one.parts.push(samples);
      one.here += samples.length;
    } else if (kind === "all") {
      one.all = true;
    } else if (kind === "stop") {
      if (one === this.plays[0] && one.on) {
        one.stop = true;
      } else {
        this.plays = this.plays.filter((each) => each !== one);
        this.tell(one, "stopped");
      }
    }
  }
  tell(one, state) {
    one.told = one.heard;
    this.port.postMessage({ play: one.play, heard: one.heard, state });
  }
  process(_, [[output]]) {
    const one = this.plays[0];
    if (!one) return true;
    if (!one.on && (one.here >= AHEAD || one.all || one.stop)) one.on = true;
    if (!one.on) return true;
    let filled = 0;
    while (filled < output.length && one.parts.length > 0) {
      const part = one.parts[0];
      const some = Math.min(output.length - filled, part.length - one.at);
      for (let i = 0; i < some; i++) output[filled + i] = part[one.at + i] / 32768;
      filled += some;
      one.at += some;
      if (one.at === part.length) {
        one.parts.shift();
        one.at = 0;
      }
    }
    one.heard += filled;
    one.here -= filled;
    if (one.stop) {
      for (let i = 0; i < output.length; i++) output[i] *= 1 - (i + 1) / output.length; // no click
      this.plays.shift();
      this.tell(one, "stopped");
    } else if (one.here === 0 && one.all) {
      this.plays.shift();
      this.tell(one, "finished");
    } else {
      if (one.here === 0) one.on = false;
      if (one.heard - one.told >= TELL_EVERY) this.tell(one, "playing");
    }
    return true;
  }
});
`;

/** A context at the rate the program uses, with one of these running in it. */
export async function withWorklet(name: "cutter" | "player", rate: number): Promise<AudioWorkletNode> {
  const context = new AudioContext({ sampleRate: rate, latencyHint: "interactive" });
  const address = URL.createObjectURL(new Blob([name === "cutter" ? CUTTER : PLAYER], { type: "text/javascript" }));
  try {
    await context.audioWorklet.addModule(address);
    const node = new AudioWorkletNode(context, name, { outputChannelCount: [1], channelCount: 1 });
    node.connect(context.destination);
    return node;
  } catch (problem) {
    void context.close();
    throw problem;
  } finally {
    URL.revokeObjectURL(address);
  }
}
