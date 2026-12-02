// This page as the meeting's microphone and speaker. It has no screens. A page uses it like this:
//
//   const sound = new TableSound(soundAddress, () => page);   // `page` is the ID from this page's `hello`, or null
//   await sound.open();                                       // in answer to a press, so the browser can ask
//   useSyncExternalStore(sound.watch, sound.now, () => CLOSED);
//   sound.level();                                            // on each animation frame, for a meter
//   await sound.open({ takeOver: true });                     // after `in_use`, if the person wants it here
//   sound.close();
//
// Everything else happens by itself. It sends the microphone's sound, and keeps the last 60 seconds that the program
// hasn't confirmed. It connects again after a lost connection, and finds a microphone that was unplugged and put back.
// It plays what the program sends, stops when it says so, and reports what was really heard.

import {
  type AnswerId,
  type PageId,
  type Played,
  type PlayId,
  SOUND,
  type SoundClosed,
  type SoundFromProgram,
  type SoundHello,
  type SoundToProgram,
} from "@buildberry/contracts";
import { Microphone, type Piece } from "./microphone";
import { Speaker } from "./speaker";

export interface SoundProblem {
  /**
   * `refused`: the person or the computer said no. `missing`: there's no microphone, or it was unplugged. `unsafe`: the
   * address isn't one where the browser allows it. `failed`: the browser can't use it. The others come from the program.
   */
  because: SoundClosed["because"] | "refused" | "missing" | "unsafe" | "failed";
  /** The same in plain words, and what to do. */
  message: string;
}

export interface Sound {
  /**
   * `reconnecting`: the line is down, and the sound is kept. `unplugged`: the line is fine and the microphone is gone.
   */
  state: "closed" | "opening" | "open" | "reconnecting" | "unplugged";
  /** Why it's closed or unplugged. Null if somebody closed it, and while all is well. */
  problem: SoundProblem | null;
  /** False while the browser doesn't let the page make sound. A press anywhere on the page changes that. */
  canPlay: boolean;
  /** What's being played now, and how much of it has been heard. */
  playing: { play: PlayId; answer: AnswerId | null; heardMs: number } | null;
}

export const CLOSED: Sound = { state: "closed", problem: null, canPlay: true, playing: null };

export const soundAddress = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/sound`;

const WORDS: Record<Exclude<SoundProblem["because"], SoundClosed["because"]>, string> = {
  refused: "Allow the microphone in the browser’s address bar, then open it again.",
  missing: "No microphone was found. Plug one in.",
  unsafe: "Open this page at its https address. The browser only allows the microphone there.",
  failed: "The browser can’t use the microphone. Close other programs that use it, then open it again.",
};

/** The program says something four times a second, so this long without a word means the line is dead. */
const SILENCE_MS = 3_000;
const RETRY_MS = [100, 250, 500, 1_000];
const MOST_KEPT = SOUND.KEEP_MS / SOUND.PIECE_MS;

export class TableSound {
  private sound: Sound = CLOSED;
  private session: Session | null = null;
  private readonly watchers = new Set<() => void>();

  constructor(
    private readonly address: () => string,
    private readonly page: () => PageId | null,
  ) {}

  readonly now = () => this.sound;

  readonly watch = (changed: () => void) => {
    this.watchers.add(changed);
    return () => void this.watchers.delete(changed);
  };

  /** How loud it is now, from 0 to 1. */
  readonly level = () => this.session?.level ?? 0;

  /** Open the microphone and the speaker. True when the program takes the sound. If not, `now().problem` says why. */
  readonly open = ({ takeOver = false } = {}): Promise<boolean> => {
    if (this.session) return this.session.opened;
    const session = new Session(this.address, this.page, takeOver, (sound) => {
      if (this.session !== session) return;
      if (sound.state === "closed") this.session = null;
      this.sound = sound;
      for (const changed of this.watchers) changed();
    });
    this.session = session;
    return session.start();
  };

  readonly close = () => this.session?.end(null);
}

/** From one opening of the microphone to its closing. */
class Session {
  level = 0;
  readonly opened: Promise<boolean>;
  private answer: (opened: boolean) => void = () => undefined;
  private sound: Sound = { ...CLOSED, state: "opening" };
  private over = false;
  private readonly stream = [...crypto.getRandomValues(new Uint8Array(16))]
    .map((one) => one.toString(16).padStart(2, "0"))
    .join("");
  private microphone: Microphone | null = null;
  private speaker: Speaker | null = null;
  private readonly answers = new Map<PlayId, AnswerId | null>();
  private kept: { number: number; frame: ArrayBuffer }[] = [];
  private socket: WebSocket | null = null;
  /** The program has said which piece it wants, so new ones can go out as they come. */
  private flowing = false;
  private heardAt = 0;
  private tries = 0;
  private retryAt = 0;
  private timer: ReturnType<typeof setInterval> | undefined;

  constructor(
    private readonly address: () => string,
    private readonly page: () => PageId | null,
    private takeOver: boolean,
    private readonly show: (sound: Sound) => void,
  ) {
    this.opened = new Promise((answer) => {
      this.answer = answer;
    });
  }

  start(): Promise<boolean> {
    this.change({ state: "opening" });
    void this.openDevices();
    return this.opened;
  }

  /** Close everything. `problem` is why, or null if somebody wanted it. */
  end(problem: SoundProblem | null) {
    if (this.over) return;
    this.over = true;
    clearInterval(this.timer);
    removeEventListener("online", this.hurry);
    removeEventListener("pagehide", this.leave);
    if (!problem && this.flowing) this.send({ type: "sound_end" });
    this.drop();
    this.microphone?.close();
    this.speaker?.close();
    this.kept = [];
    this.show({ ...CLOSED, problem });
    this.answer(false);
  }

  private async openDevices() {
    if (!navigator.mediaDevices || !("audioWorklet" in AudioContext.prototype)) {
      this.end({ because: "unsafe", message: WORDS.unsafe });
      return;
    }
    try {
      this.microphone = await Microphone.open(this.take, () => this.refresh());
      if (!this.over) this.speaker = await Speaker.open(this.played);
    } catch (problem) {
      const name = problem instanceof DOMException ? problem.name : "";
      const because =
        name === "NotAllowedError" || name === "SecurityError"
          ? "refused"
          : name === "NotFoundError"
            ? "missing"
            : "failed";
      this.end({ because, message: WORDS[because] });
    }
    if (this.over) {
      this.microphone?.close();
      this.speaker?.close();
      return;
    }
    addEventListener("online", this.hurry);
    addEventListener("pagehide", this.leave);
    // The microphone's pieces do the same more often. Timers are slowed down on a page that nobody sees.
    this.timer = setInterval(this.tick, 1_000);
    this.connect();
  }

  // The microphone

  private readonly take = ({ number, frame, level }: Piece) => {
    this.level = level;
    if (frame) {
      this.kept.push({ number, frame });
      if (this.kept.length > MOST_KEPT) this.kept.shift();
      if (this.flowing) this.socket?.send(frame);
    }
    this.tick();
  };

  private readonly tick = () => {
    if (this.over) return;
    const now = performance.now();
    this.microphone?.tick();
    this.speaker?.tick();
    if (this.socket && now - this.heardAt > SILENCE_MS) this.lost();
    else if (!this.socket && this.speaker && now >= this.retryAt) this.connect();
    this.refresh();
  };

  // The speaker

  private readonly played = (played: Played) => {
    if (this.flowing) this.send(played);
    const { play, state, heard_ms: heardMs } = played;
    if (state === "playing") {
      this.change({ playing: { play, answer: this.answers.get(play) ?? null, heardMs } });
    } else {
      this.answers.delete(play);
      if (this.sound.playing?.play === play) this.change({ playing: null });
    }
  };

  // The connection

  private connect() {
    this.drop();
    const socket = new WebSocket(this.address());
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    this.heardAt = performance.now();
    socket.onopen = () => {
      const hello: SoundHello = {
        type: "sound_hello",
        stream: this.stream,
        source: "page",
        page: this.page(),
        take_over: this.takeOver,
      };
      this.send(hello);
    };
    socket.onmessage = ({ data }) => {
      this.heardAt = performance.now();
      if (data instanceof ArrayBuffer) this.speaker?.piece(data);
      else this.read(JSON.parse(data));
    };
    socket.onclose = () => this.lost();
  }

  private read(message: SoundFromProgram) {
    switch (message.type) {
      case "sound_ack":
        this.confirmed(message.next);
        break;
      case "play":
        this.answers.set(message.play, message.answer);
        this.speaker?.play(message.play);
        break;
      case "play_sent":
        this.speaker?.all(message.play);
        break;
      case "stop_playing":
        this.speaker?.stop(message.play);
        break;
      case "sound_closed":
        this.end({ because: message.because, message: message.message });
        break;
    }
  }

  /** The program has every piece before `next`. */
  private confirmed(next: number) {
    const first = this.kept.findIndex((piece) => piece.number >= next);
    this.kept = first < 0 ? [] : this.kept.slice(first);
    if (this.flowing) return;
    this.flowing = true;
    this.takeOver = false;
    this.tries = 0;
    for (const { frame } of this.kept) this.socket?.send(frame);
    this.refresh();
    this.answer(true);
  }

  private send(message: SoundToProgram) {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
  }

  private lost() {
    this.drop();
    this.retryAt = performance.now() + RETRY_MS[Math.min(this.tries, RETRY_MS.length - 1)];
    this.tries += 1;
    this.refresh();
  }

  private drop() {
    const socket = this.socket;
    this.socket = null;
    this.flowing = false;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
  }

  private readonly hurry = () => {
    this.retryAt = 0;
    this.tick();
  };

  private readonly leave = () => this.end(null);

  // What there is to show

  private refresh() {
    if (this.over || (this.sound.state === "opening" && !this.flowing)) return;
    const here = this.microphone?.here ?? false;
    const state = !this.flowing ? "reconnecting" : here ? "open" : "unplugged";
    const problem: SoundProblem | null = here ? null : { because: "missing", message: WORDS.missing };
    const canPlay = this.speaker?.on ?? true;
    const before = this.sound;
    if (state === before.state && canPlay === before.canPlay && problem?.because === before.problem?.because) return;
    this.change({ state, problem, canPlay });
  }

  private change(change: Partial<Sound>) {
    if (this.over) return;
    this.sound = { ...this.sound, ...change };
    this.show(this.sound);
  }
}
