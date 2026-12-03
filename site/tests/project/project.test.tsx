// @vitest-environment jsdom
import type { Card, DecisionRecord } from "@buildberry/contracts";
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ProjectPage } from "@/components/project/project-page";
import type { Person } from "@/components/project/use-project";
import { EMPTY, type Live } from "@/lib/live";
import { made } from "../decisions/many";
import { EVENTS, play, RECORDS } from "../sample";

let live: Live;
let people: Person[];
let records: DecisionRecord[];
let reachable: boolean;
const asked = vi.fn();

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(location.search),
  useRouter: () => ({ push: () => undefined, prefetch: () => undefined }),
}));
vi.mock("@/lib/use-live", async (load) => ({
  ...(await load<typeof import("@/lib/use-live")>()),
  useLive: () => ({ live, ask: () => "request-1" }),
}));

const job = (id: string, text: string, changes: Partial<Person["jobs"][number]> = {}) => ({
  id: `meeting-orders/${id}`,
  text,
  due: null,
  done: false,
  meeting: "meeting-orders",
  meeting_title: "Order tracking",
  card: id,
  ...changes,
});

const PEOPLE: Person[] = [
  {
    name: "Asha",
    jobs: [job("card-a", "Pay the rent", { due: "2026-12-04" }), job("card-b", "Write the pitch")],
  },
  {
    name: "Kabir Mehta",
    jobs: [job("card-c", "Review the menu"), job("card-d", "Print the posters", { done: true })],
  },
  { name: null, jobs: [job("card-e", "Book the hall")] },
];

beforeEach(() => {
  vi.clearAllMocks();
  live = play(EVENTS);
  people = PEOPLE;
  records = Object.values(RECORDS);
  reachable = true;
  window.scrollTo = () => undefined;
  vi.stubGlobal("fetch", async (path: string) => {
    asked(path);
    if (!reachable) throw new TypeError("Failed to fetch");
    if (path === "/api/project/jobs") return Response.json(people);
    if (path === "/api/decisions") return Response.json(records);
    throw new Error(`nothing at ${path}`);
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const groups = () =>
  screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.firstChild?.textContent ?? "");
const personOf = (name: string) =>
  within(
    screen.getAllByRole("heading", { level: 3 }).find((one) => one.textContent?.startsWith(name))
      ?.parentElement as HTMLElement,
  );

test("jobs are grouped by person, open ones first, done ones folded away, and each leads to its board", async () => {
  render(<ProjectPage />);
  await screen.findByText("Pay the rent");
  expect(groups()).toEqual(["Asha", "Kabir Mehta", "No name yet"]);

  const asha = personOf("Asha").getAllByRole("link");
  expect(asha.map((link) => link.querySelector(".t")?.textContent)).toEqual(["Pay the rent", "Write the pitch"]);
  expect(asha[0].textContent).toContain("Due 4 Dec");
  expect(asha[1].textContent).toContain("No due date");
  expect(asha[0].getAttribute("href")).toBe("/board?meeting=meeting-orders&card=card-a");

  const kabir = personOf("Kabir Mehta");
  const folded = kabir.getByText("1 done job").closest("details");
  expect(folded?.open).toBe(false);
  expect(within(folded as HTMLElement).getByText("Print the posters")).toBeTruthy();
  expect(kabir.getByText("1 open")).toBeTruthy();
});

test("the newest five decisions lead to their pages, and to all of them", async () => {
  records = [
    ...Object.values(RECORDS),
    ...[1, 2, 3, 4, 5].map((i) =>
      made(`later-${i}`, { title: `Later ${i}`, decided_at: `2026-12-0${i}T10:00:00+05:30` }),
    ),
  ];
  render(<ProjectPage />);
  const beside = within(await screen.findByRole("complementary"));
  await beside.findByText("Later 5");
  const links = beside.getAllByRole("link");
  expect(links.map((link) => link.querySelector("b")?.textContent ?? link.textContent)).toEqual([
    "Later 5",
    "Later 4",
    "Later 3",
    "Later 2",
    "Later 1",
    "All decisions",
  ]);
  expect(links[0].getAttribute("href")).toBe("/decision?id=decision-later-5");
  expect(links[5].getAttribute("href")).toBe("/decisions");
});

test("with nothing saved yet, it says so and leads to a meeting", async () => {
  people = [];
  records = [];
  live = { ...EMPTY, connected: true };
  render(<ProjectPage />);
  expect(await screen.findByText(/Nobody has a job yet/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Start a meeting" })).toBeTruthy();
  expect(await screen.findByText("Nothing is final yet.")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "All decisions" })).toBeNull();
});

test("jobs show without any decision", async () => {
  records = [];
  render(<ProjectPage />);
  await screen.findByText("Pay the rent");
  expect(await screen.findByText("Nothing is final yet.")).toBeTruthy();
});

test("a job that changes in the meeting changes here too, at most every few seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { rerender } = render(<ProjectPage />);
  await screen.findByText("Pay the rent");
  await act(() => vi.advanceTimersByTimeAsync(3_100));
  const reads = asked.mock.calls.filter(([path]) => path === "/api/project/jobs").length;

  const card = (changes: Partial<Card>): Live => ({
    ...live,
    cards: [...live.cards, { ...live.cards[0], id: "card-new", kind: "job", status: "open", record: null, ...changes }],
  });
  people = [{ ...PEOPLE[0], jobs: [{ ...PEOPLE[0].jobs[0], done: true }, PEOPLE[0].jobs[1]] }, ...PEOPLE.slice(1)];
  live = card({ text: "Pay the rent" });
  rerender(<ProjectPage />);
  live = card({ text: "Pay the rent", status: "done" });
  rerender(<ProjectPage />);
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(asked.mock.calls.filter(([path]) => path === "/api/project/jobs").length).toBe(reads + 1);
  expect(await personOf("Asha").findByText("1 done job")).toBeTruthy();

  live = card({ text: "Pay the rent today", status: "done" });
  rerender(<ProjectPage />);
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(asked.mock.calls.filter(([path]) => path === "/api/project/jobs").length).toBe(reads + 1);
  await act(() => vi.advanceTimersByTimeAsync(2_100));
  expect(asked.mock.calls.filter(([path]) => path === "/api/project/jobs").length).toBe(reads + 2);
});

test("it reads again when the page comes back into view", async () => {
  render(<ProjectPage />);
  await screen.findByText("Pay the rent");
  people = [{ name: "Asha", jobs: [job("card-z", "Call the printer")] }];
  await act(async () => document.dispatchEvent(new Event("visibilitychange")));
  expect(await screen.findByText("Call the printer")).toBeTruthy();
});

test("while the page is open, it reads again now and then to catch changes made away from this board", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<ProjectPage />);
  await screen.findByText("Pay the rent");
  people = [{ name: "Asha", jobs: [job("card-z", "Call the printer")] }];
  records = [made("synced", { title: "Rewritten on the sheet" })];
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(await screen.findByText("Call the printer")).toBeTruthy();
  expect(await screen.findByText("Rewritten on the sheet")).toBeTruthy();
});

test("when the program can't be reached, it says so and tries again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  reachable = false;
  render(<ProjectPage />);
  expect((await screen.findByRole("status")).textContent).toContain("Trying again");
  reachable = true;
  await act(() => vi.advanceTimersByTimeAsync(5_100));
  expect(await screen.findByText("Pay the rent")).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull();
});
