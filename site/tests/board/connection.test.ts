import type { ToPage } from "@buildberry/contracts";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Connection } from "@/lib/connection";
import { EVENTS } from "../sample";

class FakeSocket {
  static readonly OPEN = 1;
  static all: FakeSocket[] = [];
  readyState = 1;
  sent: { type: string; request: string }[] = [];
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor() {
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {
    this.readyState = 3;
  }
  hear(...messages: ToPage[]) {
    for (const message of messages) this.onmessage?.({ data: JSON.stringify(message) });
    vi.advanceTimersByTime(50);
  }
  break() {
    this.readyState = 3;
    this.onclose?.();
  }
}
const socket = () => FakeSocket.all.at(-1) as FakeSocket;
const [hello, snapshot] = EVENTS;

let connection: Connection;
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
  FakeSocket.all = [];
  connection = new Connection(() => "ws://here/api/live");
  connection.open();
});
afterEach(() => {
  connection.close();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("messages that come together change the page once", () => {
  const changed = vi.fn();
  connection.watch(changed);
  socket().hear(hello, snapshot, ...EVENTS.slice(2, 20));
  expect(changed).toHaveBeenCalledTimes(1);
  expect(connection.now()).toMatchObject({ connected: true, ready: true });
});

test("a broken line says so, opens again, and takes over everything that happened meanwhile", () => {
  socket().hear(hello, snapshot);
  socket().break();
  expect(connection.now()).toMatchObject({ connected: false, ready: true });
  vi.advanceTimersByTime(300);
  expect(FakeSocket.all).toHaveLength(2);
  socket().hear(hello, EVENTS.at(-1) as ToPage);
  expect(connection.now().connected).toBe(true);
  expect(connection.now().cards).toHaveLength(11);
});

test("a line that falls silent counts as broken", () => {
  socket().hear(hello, snapshot);
  vi.advanceTimersByTime(7_000);
  expect(connection.now().connected).toBe(false);
  expect(FakeSocket.all.length).toBeGreaterThan(1);
});

test("it keeps trying while the program is away", () => {
  for (let i = 0; i < 6; i++) {
    socket().break();
    vi.advanceTimersByTime(2_100);
  }
  expect(FakeSocket.all).toHaveLength(7);
});

test("a request that may have been lost goes again with the same ID, and an old one doesn't", () => {
  socket().hear(hello, snapshot);
  const old = connection.ask({ type: "mute", on: true });
  vi.advanceTimersByTime(5_000);
  socket().hear(hello);
  vi.advanceTimersByTime(5_500);
  const fresh = connection.ask({ type: "stop_speaking" });
  expect(socket().sent.map((one) => one.request)).toEqual([old, fresh]);
  socket().break();
  vi.advanceTimersByTime(300);
  socket().hear(hello, snapshot);
  expect(socket().sent.map((one) => one.request)).toEqual([fresh]);
});

test("what was refused shows until the next thing is asked", () => {
  socket().hear(hello, snapshot);
  const request = connection.ask({ type: "undo", by: null, step: 3 });
  socket().hear({
    type: "refused",
    at: null,
    request,
    because: "changed_since",
    message: "Undo the newer change first.",
  });
  expect(connection.now().refused?.message).toBe("Undo the newer change first.");
  connection.ask({ type: "undo", by: null, step: 4 });
  expect(connection.now().refused).toBeNull();
});
