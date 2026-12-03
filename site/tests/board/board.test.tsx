// @vitest-environment jsdom
import { brand } from "@buildberry/contracts";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { Board } from "@/components/board/board";
import type { Live } from "@/lib/live";
import { answer, at, EVENTS, hand, health, play, RECORDS } from "../sample";

vi.stubGlobal("fetch", async () => Response.json(Object.values(RECORDS)));

function show(live: Live) {
  const ask = vi.fn(() => "request");
  const page = render(<Board live={live} ask={ask} onLeave={() => undefined} />);
  return { ask, go: (next: Live) => page.rerender(<Board live={next} ask={ask} onLeave={() => undefined} />) };
}
const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const there = (name: string | RegExp) => screen.queryByRole("button", { name }) !== null;

test("the question is answered with one press", async () => {
  const { ask } = show(at(32_000));
  await press("Just an idea");
  expect(ask).toHaveBeenLastCalledWith({ type: "answer_final", by: null, question: "question-1", answer: "idea" });
  await press("Not a decision");
  expect(ask).toHaveBeenLastCalledWith(expect.objectContaining({ answer: "not_a_decision" }));
  await press("Final");
  expect(ask).toHaveBeenLastCalledWith(expect.objectContaining({ answer: "final" }));
});

test("the talk can be read as sentences", () => {
  show(at(38_400));
  expect(screen.getByLabelText("What’s being said").textContent).toContain(
    "Okay, toh polling final, har paanch second.",
  );
});

test("making it final can be undone right there", async () => {
  const { ask } = show(at(38_400));
  expect(screen.getByText("Final. Nobody owns it yet.")).toBeTruthy();
  await press("Undo");
  expect(ask).toHaveBeenLastCalledWith({ type: "undo", by: null, step: 8 });
});

test("Ask takes the next words, or what's typed", async () => {
  const { ask, go } = show(at(60_000));
  await press("Ask");
  expect(ask).toHaveBeenLastCalledWith({ type: "ask", text: null });
  expect(screen.getByText("Ask away")).toBeTruthy();
  await press("Type a question");
  await userEvent.type(screen.getByLabelText(`Ask ${brand.agent.name}`), "Why not GraphQL?{Enter}");
  expect(ask).toHaveBeenLastCalledWith({ type: "ask", text: "Why not GraphQL?" });
  go(play([{ type: "agent", at: null, state: "thinking" }], at(60_000)));
  expect(screen.getByRole("heading", { level: 1 }).textContent?.trim()).toBe("Why not GraphQL?");
});

test("Mute, Unmute, Pause and Resume", async () => {
  const { ask, go } = show(at(60_000));
  await press("Mute");
  expect(ask).toHaveBeenLastCalledWith({ type: "mute", on: true });
  await press("Pause listening");
  expect(ask).toHaveBeenLastCalledWith({ type: "pause", on: true });
  go(play([{ type: "agent", at: null, state: "muted" }], at(60_000)));
  await press("Unmute");
  expect(ask).toHaveBeenLastCalledWith({ type: "mute", on: false });
  go(play([{ type: "agent", at: null, state: "not_listening" }], at(60_000)));
  await press("Resume");
  expect(ask).toHaveBeenLastCalledWith({ type: "pause", on: false });
});

test("the raised hand is called on or put down", async () => {
  const { ask } = show(at(89_800));
  await press(`Call on ${brand.agent.name}`);
  expect(ask).toHaveBeenLastCalledWith({ type: "call_on_hand", hand: "hand-1" });
  await press("Not now");
  expect(ask).toHaveBeenLastCalledWith({ type: "dismiss_hand", hand: "hand-1" });
});

test("while it speaks there's Stop, and Ask steps aside", async () => {
  const { ask } = show(play([{ type: "agent", at: null, state: "speaking" }, answer({})], at(60_000)));
  expect(there("Ask")).toBe(false);
  await press("Stop");
  expect(ask).toHaveBeenLastCalledWith({ type: "stop_speaking" });
});

test("an answer that was stopped shows how far it was heard", () => {
  show(play([answer({ voice: "cut_off", said: "Teen screens" })], at(60_000)));
  const later = [...document.querySelectorAll(".speech .later")].map((word) => word.textContent);
  expect(later).toEqual(["ke", "liye", "REST", "kaafi", "hai."]);
});

test("there's no button for what isn't switched on", () => {
  show({ ...play([hand({})], at(60_000)), features: ["final_question"] });
  for (const name of ["Ask", "Type a question", "Mute", "Not now"]) expect(there(name)).toBe(false);
});

test("nothing can be pressed while the sound is catching up", () => {
  const live = at(32_000);
  show(play([health(live, { state: "catching_up", behind: 9_000 })], live));
  for (const name of ["Ask", "Final", "Just an idea", "Not a decision"]) {
    expect((screen.getAllByRole("button", { name })[0] as HTMLButtonElement).disabled).toBe(true);
  }
});

test("ending takes a second press", async () => {
  const { ask } = show(at(60_000));
  await press("End the meeting");
  expect(ask).not.toHaveBeenCalled();
  await press("End the meeting?");
  expect(ask).toHaveBeenLastCalledWith({ type: "end_meeting" });
});

test("a voice gets a name", async () => {
  const { ask } = show(at(9_000));
  await press("Voice 1");
  await press("Meera");
  expect(ask).toHaveBeenLastCalledWith({ type: "name_speaker", speaker: "speaker-1", line: null, name: "Meera" });
});

test("a line whose voice isn't known gets a name of its own", async () => {
  const live = at(9_000);
  const { ask } = show({ ...live, lines: live.lines.map((line) => ({ ...line, speaker: null })) });
  await press("Someone");
  await userEvent.type(screen.getByLabelText("Somebody else"), "Tara{Enter}");
  expect(ask).toHaveBeenLastCalledWith({ type: "name_speaker", speaker: null, line: "line-1", name: "Tara" });
});

test("an item is edited, given an owner, joined to another and taken off in its place", async () => {
  const { ask } = show(at(60_000));
  const change = (card: string, changes: object) => ({
    type: "step_request",
    by: null,
    actions: [{ op: "change", card, changes }],
  });
  await press("Write the food is ready message");
  const panel = within(screen.getByRole("dialog"));
  const text = panel.getByLabelText("What it says");
  await userEvent.clear(text);
  await userEvent.type(text, "Write both messages{Enter}");
  expect(ask).toHaveBeenLastCalledWith(change("card-ready-message", { text: "Write both messages" }));
  await userEvent.click(panel.getByRole("button", { name: "Asha" }));
  expect(ask).toHaveBeenLastCalledWith(change("card-ready-message", { owner: "Asha" }));
  await userEvent.click(panel.getByRole("button", { name: "Mark as done" }));
  expect(ask).toHaveBeenLastCalledWith(change("card-ready-message", { status: "done" }));
  await userEvent.selectOptions(panel.getByLabelText("Which item"), "1");
  expect(ask).toHaveBeenLastCalledWith({
    type: "step_request",
    by: null,
    actions: [
      {
        op: "link",
        link: expect.stringMatching(/^link-[a-z0-9]+$/),
        kind: "depends_on",
        source: "card-ready-message",
        target: "card-polling",
      },
    ],
  });
  await userEvent.click(panel.getByRole("button", { name: "Take off the board" }));
  expect(ask).toHaveBeenLastCalledWith({
    type: "step_request",
    by: null,
    actions: [{ op: "withdraw", target: "card-ready-message", why: "Not needed" }],
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("the newest change by a person can be undone beside the item", async () => {
  const { ask } = show(at(61_500));
  await press("Undo the last change to number 3");
  expect(ask).toHaveBeenLastCalledWith({ type: "undo", by: null, step: 14 });
});

test("a change that the agent suggests is taken or left", async () => {
  const { ask } = show(at(90_500));
  await press("Change?");
  expect(screen.getByText(`${brand.agent.name} would move it to 3 Dec`)).toBeTruthy();
  await press("Do it");
  expect(ask).toHaveBeenLastCalledWith({
    type: "answer_suggestion",
    by: null,
    suggestion: "suggestion-1",
    take: true,
  });
});

test("what was refused is said in the program's words", () => {
  show({
    ...at(60_000),
    refused: { type: "refused", at: null, request: "r", because: "not_now", message: "That can't be done now." },
  });
  expect(screen.getByRole("alert").textContent).toBe("That can't be done now.");
});

test("every moment of the meeting can be drawn, one after the other", () => {
  const { go } = show(play(EVENTS.slice(0, 2)));
  for (let i = 3; i <= EVENTS.length; i++) act(() => go(play(EVENTS.slice(0, i))));
  expect(screen.getByText("Meeting over")).toBeTruthy();
});

test("a link to a card opens the record at its place and marks it, and a decided card leads to its decision", async () => {
  const brought = vi.fn();
  Element.prototype.scrollIntoView = brought;
  vi.spyOn(Element.prototype, "animate").mockReturnValue({
    finished: new Promise(() => undefined),
    finish() {},
    cancel() {},
  } as unknown as Animation);
  // An option has no place of its own. Its question has.
  render(
    <Board
      live={at(Number.POSITIVE_INFINITY)}
      card="card-websocket"
      readOnly
      ask={vi.fn()}
      onLeave={() => undefined}
    />,
  );
  const row = document.querySelector('[aria-current="true"]');
  expect(row?.getAttribute("data-place")).toBe("1");
  expect(brought).toHaveBeenCalled();
  await userEvent.click(row?.querySelector(".t") as Element);
  const link = screen.getByRole("link", { name: "Open the decision" });
  expect(link.getAttribute("href")).toBe("/decision?id=decision-poll-for-orders");
  vi.restoreAllMocks();
});
