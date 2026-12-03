// @vitest-environment jsdom
import type { Feature, Meeting } from "@buildberry/contracts";
import meeting from "@buildberry/contracts/samples/meeting/meeting.json";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { sumOf } from "@/components/start/past";
import { Start, splitWords, titleToday } from "@/components/start/start";
import type { Live } from "@/lib/live";
import { at, EVENTS, play } from "../sample";

const push = vi.hoisted(() => vi.fn());
const ask = vi.fn(() => "request-1");
let live: Live;
let recordings: string[];
let meetings: Meeting[];

vi.mock("next/navigation", () => {
  const router = { push, prefetch: () => undefined };
  return { useRouter: () => router };
});
vi.mock("@/lib/use-live", async (load) => ({
  ...(await load<typeof import("@/lib/use-live")>()),
  useLive: () => ({ live, ask }),
}));
const microphone = { state: "heard", open: vi.fn(async () => true) };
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
  vi.stubGlobal("fetch", async (path: string) => {
    if (path === "/api/meetings") return Response.json(meetings);
    if (path === "/api/recordings") return Response.json(recordings);
    return Response.json(last);
  });
});

test("the setup is filled in from last time, and starts a meeting at the table with one press", async () => {
  render(<Start />);
  await screen.findByText("Kabir");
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
});

test("it goes to the board once the meeting is on", async () => {
  const page = render(<Start />);
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(push).not.toHaveBeenCalled();
  live = at(0);
  page.rerender(<Start />);
  await waitFor(() => expect(push).toHaveBeenCalledWith("/board"));
});

test("a start that's refused says why, and can be tried again", async () => {
  const page = render(<Start />);
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  const message = "That isn't switched on.";
  live = { ...live, refused: { type: "refused", at: null, request: "request-1", because: "not_now", message } };
  page.rerender(<Start />);
  expect(screen.getByRole("alert").textContent).toBe(message);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" }).disabled).toBe(false);
});

test("without a microphone it says what to do, and doesn't start", () => {
  microphone.state = "refused";
  render(<Start />);
  expect(screen.getByText(/^Allow the microphone/)).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Everyone agreed, start" }).disabled).toBe(true);
});

test("the microphone is asked for before the meeting starts, and no means no meeting", async () => {
  microphone.state = "unasked";
  microphone.open.mockResolvedValueOnce(false);
  render(<Start />);
  await userEvent.click(screen.getByRole("button", { name: "Everyone agreed, start" }));
  expect(microphone.open).toHaveBeenCalled();
  expect(ask).not.toHaveBeenCalled();
});

test("a recording from the program's list plays into a new meeting", async () => {
  live = idle("table", "recordings");
  recordings = ["canteen", "last-week"];
  render(<Start />);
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
  render(<Start />);
  await userEvent.click(await screen.findByRole("button", { name: "Play “canteen”" }));
  expect(ask).toHaveBeenCalledWith(expect.objectContaining({ mode: "recording", recording: "canteen" }));
});

test("places that aren't switched on aren't there", () => {
  live = idle();
  render(<Start />);
  expect(screen.queryByRole("button")).toBeNull();
});

test("past meetings open their board, and say what came of them", async () => {
  render(<Start />);
  const link = await screen.findByRole("link", { name: /^Order tracking/ });
  expect(link.getAttribute("href")).toBe("/board?meeting=meeting-2026-11-30-order-tracking");
  expect(await screen.findByText("2 final, 1 idea, 1 open")).toBeTruthy();
});

test("a meeting that's on has the place of the setup", async () => {
  live = at(60_000);
  render(<Start />);
  expect(screen.queryByText("Start a meeting")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Open the board" }));
  expect(push).toHaveBeenCalledWith("/board");
});

test("words and titles are tidied up", () => {
  expect(splitWords(" Redis, , Vite,Redis ")).toEqual(["Redis", "Vite"]);
  expect(titleToday(new Date(2026, 11, 2, 9))).toBe("Meeting on Wed 2 Dec");
  expect(sumOf(last as never)).toBe("2 final, 1 idea, 1 open");
});
