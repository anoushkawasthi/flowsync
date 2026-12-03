// @vitest-environment jsdom
import {
  type BringIn,
  brand,
  type CallProblem,
  type CallState,
  type OnTheWay,
  type ServiceHealth,
} from "@buildberry/contracts";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { MeetPage } from "@/components/call/meet-page";
import type { Live } from "@/lib/live";
import { at, EVENTS, play } from "../sample";

const AGENT = brand.agent.name;
const CALL = "https://meet.google.com/abc-defg-hij";
const OTHER = "https://meet.google.com/xyz-wxyz-xyz";
const { replace, query } = vi.hoisted(() => ({ replace: vi.fn(), query: { call: "" } }));
let live: Live;
/** What the program says about calls, and what it was asked. */
let state: CallState;
let refusal: string | null;
let brought: BringIn[];
let stopped: string[];
let checks: ServiceHealth[];

vi.mock("next/navigation", () => {
  const router = { replace, push: vi.fn(), prefetch: () => undefined };
  return { useRouter: () => router, useSearchParams: () => new URLSearchParams(query) };
});
vi.mock("@/lib/use-live", async (load) => ({
  ...(await load<typeof import("@/lib/use-live")>()),
  useLive: () => ({ live, ask: vi.fn() }),
}));

const way = (of: Partial<OnTheWay> = {}): OnTheWay => ({
  request: "request-1",
  call: CALL,
  state: "opening",
  problem: null,
  said: "",
  do: "",
  ...of,
});
const start = () => screen.findByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" });

beforeEach(() => {
  vi.clearAllMocks();
  query.call = CALL;
  live = { ...play([EVENTS[0], EVENTS[1]]), meeting: null, features: ["table", "meet"] };
  state = { way: null, on: null };
  refusal = null;
  brought = [];
  stopped = [];
  checks = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/meetings") return Response.json([{ people: ["Asha", "Kabir"], words: ["Redis"] }]);
    if (path === "/api/ready") return Response.json(checks);
    if (init?.method === "POST") {
      if (refusal) return Response.json({ detail: refusal }, { status: 409 });
      const wish: BringIn = JSON.parse(String(init.body));
      brought.push(wish);
      state = { way: way({ request: wish.request }), on: null };
    }
    if (init?.method === "DELETE") {
      stopped.push(path);
      state = { way: null, on: null };
    }
    return Response.json(state);
  });
});

test("one press brings the agent in, says how far it is, and goes on to the board", async () => {
  const { rerender } = render(<MeetPage />);
  await screen.findByText("Kabir");
  await userEvent.type(screen.getByLabelText("It’s about"), "Login");
  expect(brought).toEqual([]);
  await userEvent.click(await start());
  expect(brought).toEqual([
    {
      request: expect.any(String),
      call: CALL,
      title: "Login",
      people: ["Asha", "Kabir"],
      words: ["Redis"],
      everyone_agreed: true,
    },
  ]);
  expect(await screen.findByText("Opening your call")).toBeTruthy();
  const { request } = brought[0];
  state = { way: way({ request, state: "asking" }), on: null };
  expect(await screen.findByText(`Let ${AGENT} in from your call`, {}, { timeout: 3000 })).toBeTruthy();
  state = { way: way({ request, state: "in_call" }), on: null };
  expect(await screen.findByText("In your call", {}, { timeout: 3000 })).toBeTruthy();
  expect(replace).not.toHaveBeenCalled();
  live = { ...at(0), features: ["meet"] };
  state = { way: null, on: { meeting: live.meeting?.id ?? "", call: CALL } };
  rerender(<MeetPage />);
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/board"), { timeout: 3000 });
});

const PROBLEMS: [CallProblem, boolean][] = [
  ["no_room", false],
  ["no_browser", false],
  ["signed_out", true],
  ["refused", false],
  ["not_let_in", false],
  ["wrong_link", false],
  ["no_way_in", true],
  ["other_meeting", false],
  ["not_started", false],
];
test.each(PROBLEMS)("%s is said with what to do, and can be tried again", async (problem, inBrowser) => {
  render(<MeetPage />);
  await userEvent.click(await start());
  const { request } = brought[0];
  state = { way: way({ request, state: "problem", problem, said: "It went wrong.", do: "Do `this`." }), on: null };
  expect((await screen.findByRole("alert", {}, { timeout: 3000 })).textContent).toContain("It went wrong.Do this.");
  expect(screen.queryByRole("link", { name: `Open ${AGENT}’s browser` }) !== null).toBe(inBrowser);
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(brought).toHaveLength(2);
  expect(await screen.findByText("Opening your call")).toBeTruthy();
});

test("a problem that this page didn't see coming is an old story", async () => {
  state = { way: way({ state: "problem", problem: "refused", said: "The host said no.", do: "" }), on: null };
  render(<MeetPage />);
  expect((await start()).disabled).toBe(false);
  expect(screen.queryByText("The host said no.")).toBeNull();
});

test("the way there can be cancelled", async () => {
  state = { way: way({ state: "asking" }), on: null };
  render(<MeetPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
  expect(stopped).toEqual(["/api/call/request-1"]);
  expect(await start()).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a way that the program forgot is said, and can be started again", async () => {
  state = { way: way(), on: null };
  render(<MeetPage />);
  await screen.findByText("Opening your call");
  state = { way: null, on: null };
  expect((await screen.findByRole("alert", {}, { timeout: 3000 })).textContent).toContain("isn’t on its way any more");
  expect((await start()).disabled).toBe(false);
});

test("what the program refuses is said in its words", async () => {
  refusal = `${AGENT} is on its way into another call.`;
  render(<MeetPage />);
  await userEvent.click(await start());
  expect((await screen.findByRole("alert")).textContent).toBe(refusal);
});

test("without the meeting room it can't be started", async () => {
  live = { ...live, features: ["table"] };
  checks = [{ name: "room", label: "Meeting room", state: "off", note: "It isn't running. Start it with `room`." }];
  render(<MeetPage />);
  expect((await start()).disabled).toBe(true);
  expect((await screen.findByText("Meeting room")).closest("li")?.textContent).toContain("It isn't running.");
});

test("this call's meeting goes straight to its board, and no second one starts", async () => {
  live = at(60_000);
  state = { way: null, on: { meeting: live.meeting?.id ?? "", call: CALL } };
  render(<MeetPage />);
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/board"));
  expect(brought).toEqual([]);
});

test("another meeting is named, with a way to its board", async () => {
  live = at(60_000);
  state = { way: null, on: { meeting: live.meeting?.id ?? "", call: OTHER } };
  render(<MeetPage />);
  expect(await screen.findByText("Another meeting is on")).toBeTruthy();
  expect(screen.getByText(live.meeting?.title ?? "?")).toBeTruthy();
  expect(replace).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Open the board" }));
  expect(replace).toHaveBeenCalledWith("/board");
});

test.each([
  "https://example.com/abc-defg-hij",
  "http://meet.google.com/abc-defg-hij",
  `${CALL}?authuser=1`,
  "https://meet.google.com/landing",
])("%s isn't a call, and a link that is one leads on", async (link) => {
  query.call = link;
  render(<MeetPage />);
  expect(screen.getByRole("alert").textContent).toContain("That isn’t a call’s link.");
  await userEvent.type(screen.getByLabelText("The call’s link"), CALL);
  await userEvent.click(screen.getByRole("button", { name: "Go on" }));
  expect(replace).toHaveBeenCalledWith(`/meet?call=${encodeURIComponent(CALL)}`);
});
