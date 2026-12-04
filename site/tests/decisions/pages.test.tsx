// @vitest-environment jsdom
import type { DecisionMoment, DecisionRecord } from "@buildberry/contracts";
import meeting from "@buildberry/contracts/samples/meeting/meeting.json";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { DecisionPage } from "@/components/decisions/decision-page";
import { DecisionsPage } from "@/components/decisions/decisions-page";
import { forget } from "@/components/decisions/use-decisions";
import { EMPTY, type Live } from "@/lib/live";
import { EVENTS, play, RECORDS } from "../sample";
import { made } from "./many";

const ask = vi.fn(() => "request-1");
let live: Live;
let records: DecisionRecord[];
let reachable: boolean;
const { push } = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(location.search),
  useRouter: () => ({ push, prefetch: () => undefined }),
}));
vi.mock("@/lib/use-live", async (load) => ({
  ...(await load<typeof import("@/lib/use-live")>()),
  useLive: () => ({ live, ask }),
}));

const sound = { play: vi.fn(), pause: vi.fn() };
const title = (id: string) => RECORDS[`decision-${id}`].shared.title;
const go = (address: string) => history.replaceState(null, "", address);
const narrow = (is: boolean) => {
  window.matchMedia = (media) =>
    ({ media, matches: is && media.includes("max-width"), addEventListener() {}, removeEventListener() {} }) as never;
};

beforeEach(() => {
  vi.clearAllMocks();
  forget();
  narrow(false);
  live = play(EVENTS);
  records = Object.values(RECORDS);
  reachable = true;
  window.scrollTo = () => undefined;
  vi.stubGlobal("fetch", async (path: string) => {
    if (!reachable) throw new TypeError("Failed to fetch");
    if (path === "/api/decisions") return Response.json(records);
    if (path === "/api/meetings") return Response.json([meeting]);
    return Response.json(EVENTS.at(-1));
  });
  let paused = true;
  Object.defineProperty(HTMLMediaElement.prototype, "paused", { configurable: true, get: () => paused });
  HTMLMediaElement.prototype.play = async function () {
    paused = false;
    sound.play(this.getAttribute("src"));
    fireEvent.play(this);
  };
  HTMLMediaElement.prototype.pause = function () {
    paused = true;
    sound.pause();
    fireEvent.pause(this);
  };
});

const beside = () => within(screen.getByRole("complementary"));
const onMap = (id: string) => within(screen.getByRole("main")).getByRole("button", { name: title(id) });

test("the map opens with the newest decision beside it, and a press on another opens it on its own page", async () => {
  go("/decisions");
  render(<DecisionsPage />);
  await screen.findByRole("button", { name: title("rest-api") });
  expect(onMap("photos-in-object-storage").getAttribute("aria-pressed")).toBe("true");
  expect(beside().getByRole("heading").textContent).toBe(title("photos-in-object-storage"));

  await userEvent.click(onMap("rest-api"));
  expect(push).toHaveBeenCalledWith("/decision?id=decision-rest-api");
  // Going back comes to the map at the one that was opened.
  expect(onMap("rest-api").getAttribute("aria-pressed")).toBe("true");
  expect(beside().getByText(RECORDS["decision-rest-api"].shared.choice)).toBeTruthy();
  expect(beside().getByRole("link", { name: "Open the decision" }).getAttribute("href")).toBe(
    "/decision?id=decision-rest-api",
  );
  expect(location.search).toBe("?id=decision-rest-api");

  await userEvent.click(beside().getByRole("button", { name: title("poll-for-orders") }));
  expect(onMap("poll-for-orders").getAttribute("aria-pressed")).toBe("true");
});

test("the search leaves what it found, on the map and in the list", async () => {
  go("/decisions");
  render(<DecisionsPage />);
  const search = await screen.findByRole("searchbox");
  await userEvent.type(search, "disk");
  expect(onMap("rest-api").className).toContain("dim");
  expect(onMap("photos-on-disk").className).not.toContain("dim");

  await userEvent.click(screen.getByRole("button", { name: "List" }));
  expect(within(screen.getByRole("main")).queryByText(title("rest-api"))).toBeNull();
  await userEvent.type(search, " nowhere");
  expect(screen.getByText("No decision has those words.")).toBeTruthy();
  expect(location.search).toBe("?show=list&q=disk+nowhere");
});

test("on a phone it opens as a list, and a decision opens in the list itself", async () => {
  narrow(true);
  go("/decisions");
  render(<DecisionsPage />);
  await screen.findByRole("heading", { name: "API" });
  expect(screen.queryByRole("complementary")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: new RegExp(title("rest-api")) }));
  expect(screen.getByText(RECORDS["decision-rest-api"].shared.why)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Open the decision" })).toBeTruthy();
});

test("a decision that's made while the page is open comes onto the map", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  go("/decisions?id=decision-rest-api");
  render(<DecisionsPage />);
  await screen.findByRole("button", { name: title("rest-api") });
  records = [...records, made("login", { title: "Log in with the college email" })];
  await act(() => vi.advanceTimersByTimeAsync(5_100));
  expect(await screen.findByRole("button", { name: "Log in with the college email" })).toBeTruthy();
  expect(onMap("rest-api").getAttribute("aria-pressed")).toBe("true");
  vi.useRealTimers();
});

test("before anything is final, it leads to a meeting", async () => {
  go("/decisions");
  records = [];
  live = { ...EMPTY, connected: true };
  render(<DecisionsPage />);
  await screen.findByText("Nothing is final yet.");
  expect(screen.getByRole("link", { name: "Start a meeting" })).toBeTruthy();
  expect(screen.queryByRole("searchbox")).toBeNull();
});

test("when the program can't be reached, it says so", async () => {
  go("/decisions");
  reachable = false;
  render(<DecisionsPage />);
  expect((await screen.findByRole("status")).textContent).toContain("Trying again");
});

const open = async (id: string) => {
  go(`/decision?id=decision-${id}`);
  render(<DecisionPage />);
  await screen.findByRole("heading", { level: 1 });
};

test("a decision's page has everything about it, opened straight from a link", async () => {
  await open("poll-for-orders");
  const { shared, private: own } = RECORDS["decision-poll-for-orders"];
  const main = within(screen.getByRole("main"));
  expect(main.getByRole("heading", { level: 1 }).textContent).toContain("Polling");
  expect(main.getByText(shared.choice)).toBeTruthy();
  expect(main.getByText(shared.why)).toBeTruthy();
  const exact = [...document.querySelectorAll(".exact")].map((word) => word.textContent).join("");
  expect(exact.trim()).toBe(own.moment?.words);
  expect(main.getByRole("link", { name: "Open the meeting" }).getAttribute("href")).toBe(
    `/board?meeting=${shared.meeting_id}`,
  );
  const facts = beside();
  expect(facts.getByText(shared.rejected[0].option)).toBeTruthy();
  expect(facts.getByText("There are fewer than 200 people at once.")).toBeTruthy();
  expect(facts.getByText("Owner")).toBeTruthy();
  expect(facts.getByRole("link", { name: title("rest-api") })).toBeTruthy();
  expect(facts.getByText("History")).toBeTruthy();
});

test("a decision made since the last page is never said to be missing", async () => {
  await open("rest-api");
  cleanup();
  records = [...records, made("login", { title: "Log in with the college email" })];
  go("/decision?id=decision-login");
  render(<DecisionPage />);
  expect(screen.queryByText("This decision isn’t here.")).toBeNull();
  expect(await screen.findByRole("heading", { level: 1, name: /college email/ })).toBeTruthy();
});

test("a decision that isn't there says so", async () => {
  await open("nowhere");
  expect(screen.getByText("This decision isn’t here.")).toBeTruthy();
});

test("the owner is chosen while the decision's meeting is on the board", async () => {
  live = { ...live, connected: true };
  await open("poll-for-orders");
  await userEvent.click(beside().getByRole("button", { name: /No owner yet/ }));
  await userEvent.click(beside().getByRole("button", { name: "Kabir" }));
  const card = live.cards.find((one) => one.record === "decision-poll-for-orders");
  expect(ask).toHaveBeenCalledWith({
    type: "step_request",
    by: null,
    actions: [{ op: "change", card: card?.id, changes: { owner: "Kabir" } }],
  });
});

test("after the meeting, the owner is only told", async () => {
  live = { ...EMPTY, connected: true };
  await open("poll-for-orders");
  expect(beside().getByText("No owner")).toBeTruthy();
  expect(beside().queryByRole("button")).toBeNull();
});

test("the voice plays with one press, and stops with the next", async () => {
  await open("rest-api");
  await userEvent.click(screen.getByRole("button", { name: "Play the clip" }));
  expect(sound.play).toHaveBeenCalledWith(`/api/clips/${RECORDS["decision-rest-api"].private.moment?.clip}`);
  await userEvent.click(screen.getByRole("button", { name: "Pause the clip" }));
  expect(sound.pause).toHaveBeenCalled();
});

const withVoice = (changes: Partial<DecisionMoment>) => {
  const record = RECORDS["decision-rest-api"];
  const none = { clip: null, clip_start: null, no_clip: null };
  const moment = { ...(record.private.moment as DecisionMoment), ...none, ...changes };
  records = [{ ...record, private: { ...record.private, moment } }];
};

for (const [no_clip, words] of [
  ["being_cut", /is being cut out/],
  ["no_sound", /no sound of this moment/],
  ["failed", /couldn’t be cut/],
  ["deleted", /were deleted/],
] as const) {
  test(`a clip that is ${no_clip.replace("_", " ")} has its reason in words and no player`, async () => {
    withVoice({ no_clip });
    await open("rest-api");
    expect(screen.getByText(words)).toBeTruthy();
    expect(document.querySelector("audio, .player")).toBeNull();
    expect(document.querySelector(".exact")).toBeTruthy();
  });
}

test("the player comes by itself when the clip has been cut", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  live = { ...EMPTY, connected: true };
  withVoice({ no_clip: "being_cut" });
  await open("rest-api");
  withVoice({ clip: "clip-rest-api" });
  await act(() => vi.advanceTimersByTimeAsync(1_700));
  expect(await screen.findByRole("button", { name: "Play the clip" })).toBeTruthy();
  vi.useRealTimers();
});

test("a clip that can't be opened has no player either", async () => {
  await open("rest-api");
  fireEvent.error(document.querySelector("audio") as HTMLAudioElement);
  expect(screen.getByText(/can’t be opened right now/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Play the clip" })).toBeNull();
});

test("the arrow keys move the voice, and stop at its ends", async () => {
  await open("rest-api");
  const audio = document.querySelector("audio") as HTMLAudioElement;
  Object.defineProperty(audio, "duration", { configurable: true, value: 2 });
  fireEvent.loadedMetadata(audio);
  const bar = screen.getByRole("slider");
  const at = () => bar.getAttribute("aria-valuetext");
  fireEvent.keyDown(bar, { key: "ArrowLeft" });
  expect(at()).toBe("0:00 of 0:02");
  fireEvent.keyDown(bar, { key: "ArrowRight" });
  expect(at()).toBe("0:01 of 0:02");
  for (let press = 0; press < 3; press++) fireEvent.keyDown(bar, { key: "ArrowRight" });
  expect(at()).toBe("0:02 of 0:02");
});

test("words fill in with the voice when it's known where the clip begins, and all stay when it isn't", async () => {
  const { start, end } = RECORDS["decision-rest-api"].private.moment as DecisionMoment;
  const faint = () => document.querySelectorAll(".later").length;
  const listen = async (seconds: number) => {
    const audio = document.querySelector("audio") as HTMLAudioElement;
    Object.defineProperty(audio, "duration", { configurable: true, value: 12 });
    fireEvent.loadedMetadata(audio);
    fireEvent.change(screen.getByRole("slider"), { target: { value: String(seconds) } });
  };
  withVoice({ clip: "clip-rest-api", clip_start: start - 1_000 });
  await open("rest-api");
  expect(faint()).toBe(0);
  await listen(0.5);
  const all = document.querySelectorAll(".lines span").length;
  expect(faint()).toBe(all);
  await listen(1 + (end - start) / 2000);
  expect(faint()).toBeGreaterThan(0);
  expect(faint()).toBeLessThan(all);
  await waitFor(() => expect(screen.getByRole("slider").getAttribute("aria-valuetext")).toMatch(/of 0:12$/));
});

test("a decision from Slack links to its thread in place of the voice", async () => {
  const thread = "https://team.slack.com/archives/C01/p1764763200000100";
  records = [...records, made("sessions", { title: "Sessions in Postgres" }, { thread })];
  go("/decision?id=decision-sessions");
  render(<DecisionPage />);
  const link = await screen.findByRole("link", { name: "Open the thread" });
  expect(link.getAttribute("href")).toBe(thread);
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  expect(screen.getByRole("heading", { name: "Decided in Slack" })).toBeTruthy();
  expect(screen.queryByText("Hear it being decided")).toBeNull();
});

test("a thread address that isn't https on slack.com is no link", async () => {
  for (const [n, thread] of [
    "http://team.slack.com/archives/C01/p1",
    "https://slack.com.evil.example/archives/C01/p1",
    "javascript:alert(1)",
  ].entries()) {
    cleanup();
    records = [...Object.values(RECORDS), made(`odd-${n}`, { title: `Odd ${n}` }, { thread })];
    go(`/decision?id=decision-odd-${n}`);
    render(<DecisionPage />);
    await screen.findByRole("heading", { name: `Odd ${n}` });
    expect(screen.queryByRole("link", { name: "Open the thread" })).toBeNull();
  }
});

test("a decision from the team's sheet links to it, if the address is https on docs.google.com", async () => {
  const sheet = "https://docs.google.com/spreadsheets/d/made-up/edit#gid=7";
  const odd = [
    "http://docs.google.com/spreadsheets/d/a/edit",
    "https://docs.google.com.evil.example/a",
    "javascript:1",
  ];
  for (const [n, address] of [sheet, ...odd].entries()) {
    cleanup();
    records = [...Object.values(RECORDS), made(`typed-${n}`, { title: `Typed ${n}` }, { sheet: address })];
    go(`/decision?id=decision-typed-${n}`);
    render(<DecisionPage />);
    await screen.findByRole("heading", { name: `Typed ${n}` });
    const link = screen.queryByRole("link", { name: "Open the sheet" });
    expect(link?.getAttribute("href")).toBe(n === 0 ? sheet : undefined);
    expect(screen.queryByRole("heading", { name: "Written in the team’s sheet" }) !== null).toBe(n === 0);
  }
});
