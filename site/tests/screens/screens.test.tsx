// @vitest-environment jsdom
// Pictures of a shared screen on the board's cards and on a decision's page. The pictures are made up: no file is
// loaded, only their addresses and shapes are looked at.
import type { Screen, ToPage } from "@buildberry/contracts";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { Board } from "@/components/board/board";
import { byCard } from "@/components/screens/screens";
import { ScreensOf } from "@/components/screens/screens-of";
import type { Live } from "@/lib/live";
import { EVENTS, play, RECORDS } from "../sample";

const MEETING = "meeting-2026-11-30-order-tracking";
const JOB = "Write the food is ready message, in Hindi and English";
const IDEA = "Dark mode";
const GRAPHQL = "GraphQL for the order history";

const made = (id: string, cards: string[], at = 50_000): Screen => ({ id, at, width: 1600, height: 900, cards });
const came = (one: Screen): ToPage => ({ type: "screen", at: null, screen: one });
const hello = (features: string[]): ToPage => ({ type: "hello", at: null, page: "page-test", features }) as ToPage;
const withScreens = (live: Live, ...messages: ToPage[]) =>
  play([hello([...live.features, "screens"]), ...messages], live);

let saved: Screen[];
let asked: string[];

beforeEach(() => {
  saved = [];
  asked = [];
  vi.stubGlobal("fetch", async (path: string) => {
    asked.push(path);
    if (path === `/api/meetings/${MEETING}/screens`) return Response.json(saved);
    return Response.json(Object.values(RECORDS));
  });
});

function show(live: Live, readOnly = false) {
  const page = render(<Board live={live} readOnly={readOnly} ask={() => "request"} onLeave={() => undefined} />);
  return (next: Live) =>
    page.rerender(<Board live={next} readOnly={readOnly} ask={() => "request"} onLeave={() => undefined} />);
}
const pictureFor = (name: string) => screen.queryByRole("button", { name: `See the shared screen: ${name}` });
const settle = () => act(async () => undefined);

test("a picture that arrives live goes onto its card, with its space kept by its shape", async () => {
  const before = withScreens(play(EVENTS));
  const go = show(before);
  await settle();
  expect(pictureFor(JOB)).toBeNull();
  go(play([came(made("screen-blue-button", ["card-ready-message"]))], before));
  const picture = pictureFor(JOB);
  expect(picture).not.toBeNull();
  expect(picture?.style.aspectRatio).toBe("1600 / 900");
  const img = picture?.querySelector("img");
  expect(img?.getAttribute("src")).toBe("/api/screens/screen-blue-button");
  expect(img?.getAttribute("loading")).toBe("lazy");
  expect([img?.getAttribute("width"), img?.getAttribute("height")]).toEqual(["1600", "900"]);
});

test("one picture can belong to two cards", async () => {
  const live = withScreens(play(EVENTS), came(made("screen-menu", ["card-ready-message"])));
  const go = show(live);
  go(play([came(made("screen-menu", ["card-ready-message", "card-dark-mode"]))], live));
  const both = [pictureFor(JOB), pictureFor(IDEA)].map((one) => one?.querySelector("img")?.getAttribute("src"));
  expect(both).toEqual(["/api/screens/screen-menu", "/api/screens/screen-menu"]);
});

test("a page that opens later fetches the meeting's pictures", async () => {
  saved = [made("screen-order-page", ["card-graphql"])];
  show(withScreens(play(EVENTS)));
  await waitFor(() => expect(pictureFor(GRAPHQL)).not.toBeNull());
  expect(asked).toContain(`/api/meetings/${MEETING}/screens`);
});

test("deleted pictures go, also on a page that shows an earlier meeting", async () => {
  saved = [made("screen-order-page", ["card-graphql"])];
  const live = withScreens(play(EVENTS));
  const go = show(live, true);
  await waitFor(() => expect(pictureFor(GRAPHQL)).not.toBeNull());
  go(play([came(made("screen-order-page", []))], live));
  expect(pictureFor(GRAPHQL)).toBeNull();
});

test("a picture from another meeting never comes onto this board", () => {
  const earlier = [{ screen: made("screen-old", ["card-dark-mode"]), meeting: "meeting-earlier" }];
  expect(byCard([], earlier, MEETING)).toEqual({});
  const now = [{ screen: made("screen-new", ["card-dark-mode"]), meeting: MEETING }];
  expect(byCard([], now, MEETING)["card-dark-mode"]?.id).toBe("screen-new");
  // What was saved for this meeting is changed by a later message, wherever that came.
  expect(
    byCard(
      [made("screen-old", ["card-dark-mode"])],
      earlier.map((one) => ({ ...one, screen: made("screen-old", []) })),
      MEETING,
    ),
  ).toEqual({});
});

test("nothing is shown or fetched while the feature is off", async () => {
  saved = [made("screen-order-page", ["card-graphql"])];
  show(play([came(made("screen-blue-button", ["card-ready-message"]))], play(EVENTS)));
  await settle();
  expect(pictureFor(JOB)).toBeNull();
  expect(pictureFor(GRAPHQL)).toBeNull();
  expect(asked).not.toContain(`/api/meetings/${MEETING}/screens`);
});

test("a picture that can't be loaded takes no space", async () => {
  show(withScreens(play(EVENTS), came(made("screen-broken", ["card-ready-message"]))));
  const img = pictureFor(JOB)?.querySelector("img");
  expect(img).toBeTruthy();
  fireEvent.error(img as HTMLImageElement);
  expect(pictureFor(JOB)).toBeNull();
});

test("the large view is a dialog named by the card, and works with the keyboard", async () => {
  show(withScreens(play(EVENTS), came(made("screen-blue-button", ["card-ready-message"]))));
  const small = pictureFor(JOB) as HTMLElement;
  small.focus();
  await userEvent.keyboard("{Enter}");
  const dialog = screen.getByRole("dialog", { name: JOB });
  const close = within(dialog).getByRole("button", { name: "Close" });
  expect(document.activeElement).toBe(close); // the focus goes in
  expect(within(dialog).getByRole("img").getAttribute("src")).toBe("/api/screens/screen-blue-button");
  // A browser gives the focus to nothing behind a dialog that is still open, so it has to be closed first.
  const openWhenFocused: boolean[] = [];
  small.addEventListener("focus", () => openWhenFocused.push(dialog.hasAttribute("open")));
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(small); // and comes back
  expect(openWhenFocused).toEqual([false]);

  await userEvent.click(small);
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();

  await userEvent.click(small);
  await userEvent.click(screen.getByRole("dialog")); // beside the picture
  expect(screen.queryByRole("dialog")).toBeNull();
  await userEvent.click(small);
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("img")); // on it, it stays
  expect(screen.getByRole("dialog")).toBeTruthy();
});

test("a decision's page shows the pictures of its cards", async () => {
  saved = [made("screen-order-page", ["card-polling", "card-ready-message"])];
  const live = withScreens(play(EVENTS));
  const record = RECORDS["decision-poll-for-orders"];
  render(<ScreensOf record={record} meeting={MEETING} cards={live.cards} live={live} />);
  const section = await screen.findByRole("region", { name: "On the shared screen" });
  const pictures = within(section).getAllByRole("button");
  expect(pictures).toHaveLength(1);
  expect(pictures[0].getAttribute("aria-label")).toBe(`See the shared screen: ${record.shared.title}`);
});

test("a decision without pictures has no place for them", async () => {
  const live = withScreens(play(EVENTS));
  render(<ScreensOf record={RECORDS["decision-poll-for-orders"]} meeting={MEETING} cards={live.cards} live={live} />);
  await settle();
  expect(screen.queryByRole("region", { name: "On the shared screen" })).toBeNull();
});
