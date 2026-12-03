// The page's line to the program. It opens again by itself, and the program then sends everything there is to show.

import type { FromPage, RequestId, ToPage } from "@buildberry/contracts";
import { EMPTY, type Live, take } from "./live";

type Without<T, K extends string> = T extends unknown ? Omit<T, K> : never;
/** What a page asks for. The connection gives it its ID. */
export type Asked = Without<FromPage, "request">;

/** Messages that come together are shown together, so one change on the board is one move. */
const TOGETHER_MS = 30;
/** The program says how it's doing every second, so this long without a word means the line is dead. */
const SILENCE_MS = 6_000;
/** A request this young when the line broke may not have arrived. The program carries out each ID only once. */
const STILL_MEANT_MS = 10_000;
const RETRY_MS = [250, 500, 1_000, 2_000];

const newId = () =>
  [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
/** The end of an ID for something new on the board. */
export const shortId = () => newId().slice(0, 12);

export class Connection {
  private live: Live = EMPTY;
  private socket: WebSocket | null = null;
  private readonly watchers = new Set<() => void>();
  private readonly sent = new Map<RequestId, { text: string; at: number }>();
  private waiting: ToPage[] = [];
  private tries = 0;
  private flushing: ReturnType<typeof setTimeout> | undefined;
  private retrying: ReturnType<typeof setTimeout> | undefined;
  private silence: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly address: () => string) {}

  readonly now = () => this.live;

  readonly watch = (changed: () => void) => {
    this.watchers.add(changed);
    return () => void this.watchers.delete(changed);
  };

  readonly open = () => {
    this.close();
    const socket = new WebSocket(this.address());
    this.socket = socket;
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      this.waiting.push(JSON.parse(event.data));
      this.flushing ??= setTimeout(this.flush, TOGETHER_MS);
      this.listen();
    };
    socket.onclose = () => {
      if (this.socket === socket) this.lost();
    };
    this.listen();
  };

  readonly close = () => {
    clearTimeout(this.retrying);
    clearTimeout(this.silence);
    clearTimeout(this.flushing);
    this.flushing = undefined;
    this.waiting = [];
    const socket = this.socket;
    this.socket = null;
    socket?.close();
  };

  /** Ask for something. What comes of it arrives as messages, like everybody else's changes. */
  readonly ask = (asked: Asked): RequestId => {
    const request = newId();
    const text = JSON.stringify({ ...asked, request });
    this.sent.set(request, { text, at: Date.now() });
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(text);
    if (this.live.refused) this.show({ ...this.live, refused: null });
    return request;
  };

  private listen() {
    clearTimeout(this.silence);
    this.silence = setTimeout(() => this.lost(), SILENCE_MS);
  }

  private lost() {
    this.close();
    if (this.live.connected) this.show({ ...this.live, connected: false });
    const wait = RETRY_MS[Math.min(this.tries, RETRY_MS.length - 1)];
    this.tries += 1;
    this.retrying = setTimeout(this.open, wait);
  }

  private readonly flush = () => {
    this.flushing = undefined;
    const messages = this.waiting;
    this.waiting = [];
    let next = this.live;
    for (const message of messages) {
      next = take(next, message);
      if (message.type === "refused") this.sent.delete(message.request);
      if (message.type === "snapshot" && !next.connected) {
        next = { ...next, connected: true };
        this.tries = 0;
        this.sendAgain();
      }
    }
    this.show(next);
  };

  private sendAgain() {
    for (const [request, { text, at }] of this.sent) {
      if (Date.now() - at > STILL_MEANT_MS) this.sent.delete(request);
      else this.socket?.send(text);
    }
  }

  private show(next: Live) {
    if (next === this.live) return;
    this.live = next;
    for (const changed of this.watchers) changed();
  }
}
