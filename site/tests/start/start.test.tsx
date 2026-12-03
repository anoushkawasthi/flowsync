// @vitest-environment jsdom
import { type BringIn, brand, type Feature, type Meeting, type ServiceHealth } from "@buildberry/contracts";
import meeting from "@buildberry/contracts/samples/meeting/meeting.json";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { sumOf } from "@/components/start/past";
import { titleToday } from "@/components/start/setup";
import { Start, splitWords } from "@/components/start/start";
import type { Live } from "@/lib/live";
import { SoundContext, SoundProvider } from "@/lib/use-sound";
import { at, EVENTS, play } from "../sample";
import { closed, pretendTable } from "../sound";

const push = vi.hoisted(() => vi.fn());
const ask = vi.fn(() => "request-1");
let live: Live;
let recordings: string[];
let meetings: Meeting[];
let checks: ServiceHealth[];
let brought: BringIn[];
const CALL = "https://meet.google.com/abc-defg-hij";
let there: ReturnType<typeof pretendTable>;
const readyAsked = vi.fn();

const page = () => (
  <SoundContext value={there.table}>
    <Start />
  </SoundContext>
);
const service = (name: string, label: string, state: ServiceHealth["state"], note = "") => ({
  name,
  label,
  state,
  note,
});

vi.mock("next/navigation", () => {
  const router = { push, prefetch: () => undefined };
  return { useRouter: () => router };
});
vi.mock("@/lib/use-live", async (load) => ({
  ...(await load<typeof import("@/lib/use-live")>()),
  useLive: () => ({ live, ask }),
}));
const microphone = { state: "heard", open: vi.fn(async () => true) };
const tableClosed = vi.hoisted(() => vi.fn());
vi.mock("@/lib/sound/table", async (load) => {
  const real = await load<typeof import("@/lib/sound/table")>();
  return {
    ...real,
    TableSound: class extends real.TableSound {
      override close = tableClosed;
    },
  };
});
vi.mock("@/components/start/microphone", () => ({ useMicrophone: () => microphone }));

const last = EVENTS.at(-1);
const idle = (...features: Feature[]): Live => ({
  ...play([EVENTS[0], EVENTS[1]]),
  meeting: null,
  features,
});

beforeEach(() => {
  vi.clearAllMocks();
  live = idle("table");
  recordings = [];
  meetings = [meeting as unknown as Meeting];
  microphone.state = "heard";
  checks = [];
  brought = [];
  there = pretendTable();
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/meetings") return Response.json(meetings);
    if (path === "/api/ready") {
      readyAsked();
      return Response.json(checks);
    }
    if (path === "/api/call") {
      if (init?.method !== "POST") return Response.json({ way: null, on: null });
      const wish = JSON.parse(String(init.body));
      brought.push(wish);
      const way = { request: wish.request, call: wish.call, state: "opening", problem: null, said: "", do: "" };
      return Response.json({ way, on: null });
    }
    if (path === "/api/recordings") return Response.json(recordings);
    return Response.json(last);
  });
});

test("the setup is filled in from last time, and starts a meeting at the table with one press", async () => {
  render(page());
  await screen.findByText("Kabir");
  expect(screen.getByRole("link", { name: `What ${brand.product.name} does` }).getAttribute("href")).toBe("/tour");
  expect(screen.getByRole("link", { name: `What ${brand.product.name} does` }).getAttribute("target")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Remove Meera" }));
  await userEvent.type(screen.getByLabelText("Who’s here"), "Tara{Enter}");
  await userEvent.type(screen.getByLabelText("It’s about"), "Login");
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(ask).toHaveBeenCalledWith({
    type: "start_meeting",
    mode: "table",
    title: "Login",
    people: ["Asha", "Kabir", "Tara"],
    words: ["WebSocket", "polling", "GraphQL", "REST", "object storage"],
    recording: null,
    everyone_agreed: true,
  });
  expect(screen.getByRole("link", { name: `What ${brand.product.name} does` }).getAttribute("target")).toBe("_blank");
});

test("leaving the pages that share the microphone closes it", () => {
  render(<SoundProvider>{null}</SoundProvider>).unmount();
  expect(tableClosed).toHaveBeenCalled();
});

test("it goes to the board once the meeting is on", async () => {
  const { rerender } = render(page());
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(push).not.toHaveBeenCalled();
  live = at(0);
  rerender(page());
  await waitFor(() => expect(push).toHaveBeenCalledWith("/board"));
});

test("a start that's refused says why, and can be tried again", async () => {
  const { rerender } = render(page());
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  const message = "That isn't switched on.";
  live = { ...live, refused: { type: "refused", at: null, request: "request-1", because: "not_now", message } };
  rerender(page());
  expect(screen.getByRole("alert").textContent).toBe(message);
  expect(there.table.close).toHaveBeenCalled();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" }).disabled).toBe(false);
});

/** What the page says beside the start button about it. */
const whyNot = (button: HTMLElement) =>
  document.getElementById(button.getAttribute("aria-describedby") ?? "")?.textContent;

test("without a microphone it says what to do, beside the start too, and doesn't start", () => {
  microphone.state = "refused";
  render(page());
  expect(screen.getAllByText(/^Allow the microphone/)).toHaveLength(2);
  const start = screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" });
  expect(start.disabled).toBe(true);
  expect(whyNot(start)).toMatch(/^Allow the microphone/);
});

test("a start that can't be pressed while the connection is away says so beside it", () => {
  live = { ...live, connected: false };
  render(page());
  const start = screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" });
  expect(start.disabled).toBe(true);
  expect(whyNot(start)).toBe(`Can’t reach ${brand.product.name}. Trying again.`);
});

test("a start that can be pressed says nothing beside it", () => {
  render(page());
  const start = screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" });
  expect(start.disabled).toBe(false);
  expect(start.getAttribute("aria-describedby")).toBeNull();
});

test("the microphone opens before the meeting starts, and no means no meeting", async () => {
  there = pretendTable(undefined, [closed("refused", "Allow the microphone.")]);
  render(page());
  expect(there.table.open).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(there.table.open).toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toBe("Allow the microphone.");
  expect(ask).not.toHaveBeenCalled();
});

test("a microphone that another page has can be taken over", async () => {
  there = pretendTable(undefined, [closed("in_use", "Another page has the microphone.")]);
  render(page());
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(screen.getByRole("alert").textContent).toBe("Another page has the microphone.");
  await userEvent.click(screen.getByRole("button", { name: "Use this one, and start" }));
  expect(there.table.open).toHaveBeenLastCalledWith({ takeOver: true });
  expect(ask).toHaveBeenCalledWith(expect.objectContaining({ mode: "table", everyone_agreed: true }));
});

test("what the ready check finds is said with how to fix it, and checked again only when asked", async () => {
  checks = [
    service("sarvam-key", "Sarvam key", "down", "Put it into `agent/.env`."),
    service("soniox-key", "Soniox key", "ok"),
    service("room", "Meeting room", "off", "It isn't running."),
    service("memory", "Free memory", "down", "Too little for a meeting."),
  ];
  const { rerender } = render(page());
  const line = (await screen.findByText("Sarvam key")).closest("li");
  expect(line?.textContent).toBe("Sarvam key Put it into agent/.env.");
  for (const name of ["Soniox key", "Meeting room", "Free memory"]) expect(screen.queryByText(name)).toBeNull();
  rerender(page());
  expect(readyAsked).toHaveBeenCalledTimes(1);
  checks = [];
  await userEvent.click(screen.getByRole("button", { name: "Check again" }));
  await waitFor(() => expect(screen.queryByText("Sarvam key")).toBeNull());
  expect(readyAsked).toHaveBeenCalledTimes(2);
});

test("Google Meet is there only while the program has it, and brings the agent into the call of a link", async () => {
  checks = [
    service("room", "Meeting room", "ok"),
    service("call", "Sound of the call", "off", "Its browser isn't in a call."),
    service("address", "Address", "down", "Chrome allows the microphone only over https."),
  ];
  const { rerender } = render(page());
  expect(screen.queryByRole("button", { name: /^Google Meet/ })).toBeNull();
  live = idle("table", "meet");
  rerender(page());
  await userEvent.click(screen.getByRole("button", { name: /^Google Meet/ }));
  expect(await screen.findByText("Meeting room")).toBeTruthy();
  expect(screen.queryByText("Its browser isn't in a call.")).toBeNull();
  expect(screen.queryByText("Address")).toBeNull();

  const go = () => userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  await go();
  expect(screen.getByRole("alert").textContent).toBe("Put in the call’s link first.");
  await userEvent.type(screen.getByLabelText("The call’s link"), "https://example.com/abc-defg-hij");
  await go();
  expect(screen.getByRole("alert").textContent).toContain("That isn’t a call’s link.");
  expect(brought).toEqual([]);
  await userEvent.clear(screen.getByLabelText("The call’s link"));
  await userEvent.type(screen.getByLabelText("The call’s link"), CALL);
  await go();
  expect(await screen.findByText("Opening your call")).toBeTruthy();
  expect(brought).toEqual([expect.objectContaining({ call: CALL, people: ["Asha", "Kabir", "Meera"] })]);
  expect(there.table.open).not.toHaveBeenCalled();
  expect(ask).not.toHaveBeenCalled();
});

test("a call that somebody joined by hand needs no link", async () => {
  live = { ...idle("meet") };
  if (live.health) live.health = { ...live.health, services: [service("call", "Sound of the call", "ok")] };
  render(page());
  const byHand = screen.getByRole("link", { name: `Open ${brand.agent.name}’s browser` });
  expect(byHand.getAttribute("href")).toBe("/api/room");
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(ask).toHaveBeenCalledWith(expect.objectContaining({ mode: "meet", recording: null, everyone_agreed: true }));
  expect(brought).toEqual([]);
});

test("a recording from the program's list plays into a new meeting", async () => {
  live = idle("table", "recordings");
  recordings = ["canteen", "last-week"];
  render(page());
  await userEvent.click(screen.getByRole("button", { name: /^A recording/ }));
  await userEvent.click(await screen.findByRole("button", { name: "last-week" }));
  await userEvent.click(screen.getByRole("button", { name: "Play it" }));
  expect(ask).toHaveBeenCalledWith(
    expect.objectContaining({ mode: "recording", recording: "last-week", title: "last-week", everyone_agreed: false }),
  );
});

test("with no meetings yet, the first recording is offered", async () => {
  live = idle("table", "recordings");
  recordings = ["canteen"];
  meetings = [];
  render(page());
  await userEvent.click(await screen.findByRole("button", { name: "Play “canteen”" }));
  expect(ask).toHaveBeenCalledWith(expect.objectContaining({ mode: "recording", recording: "canteen" }));
});

test("places that aren't switched on aren't there", () => {
  live = idle();
  render(page());
  expect(screen.queryByRole("button")).toBeNull();
});

test("past meetings open their board, and say what came of them", async () => {
  render(page());
  const link = await screen.findByRole("link", { name: /^Order tracking/ });
  expect(link.getAttribute("href")).toBe("/board?meeting=meeting-2026-11-30-order-tracking");
  expect(await screen.findByText("2 final, 1 idea, 1 open")).toBeTruthy();
});

test("a meeting that's on has the place of the setup", async () => {
  live = at(60_000);
  render(page());
  expect(screen.queryByText("Start a meeting")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Open the board" }));
  expect(push).toHaveBeenCalledWith("/board");
});

test("words and titles are tidied up", () => {
  expect(splitWords(" Redis, , Vite,Redis ")).toEqual(["Redis", "Vite"]);
  expect(titleToday(new Date(2026, 11, 2, 9))).toBe("Meeting on Wed 2 Dec");
  expect(sumOf(last as never)).toBe("2 final, 1 idea, 1 open");
});
