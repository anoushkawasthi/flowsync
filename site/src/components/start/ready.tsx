// The ready check: what a meeting needs, checked by itself. A line only asks for something if it's wrong.

import { brand, type Health, type MeetingMode, type ServiceHealth } from "@buildberry/contracts";
import { type RefObject, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { Note } from "@/components/shared/note";
import { chime } from "@/lib/chime";
import type { Live } from "@/lib/live";
import { useSaved } from "@/lib/use-live";
import type { MicrophoneState } from "./microphone";

type Check = { state: "ok" | "wait" | "fix"; text: string; label?: string };

export function microphoneCheck(state: MicrophoneState): Check {
  switch (state) {
    case "checking":
      return { state: "wait", text: "Checking the microphone…" };
    case "quiet":
      return { state: "wait", text: "Say something to test the microphone" };
    case "heard":
      return { state: "ok", text: "Microphone hears you" };
    case "refused":
      return { state: "fix", text: "Allow the microphone in the browser’s address bar, then this checks again" };
    case "missing":
      return { state: "fix", text: "No microphone was found. Plug one in, then check again" };
    case "unsafe":
      return {
        state: "fix",
        text: "Open this page at its https address. The browser only allows the microphone there",
      };
    case "unasked":
      return { state: "ok", text: "Test the microphone" };
  }
}

export function connectionCheck(live: Live): Check {
  if (live.connected) return { state: "ok", text: "Connection is good" };
  return live.ready
    ? { state: "fix", text: `Can’t reach ${brand.product.name}. Trying again.` }
    : { state: "wait", text: "Checking the connection…" };
}

export function serverCheck(health: Health | null): Check {
  if (!health) return { state: "wait", text: "Checking the server…" };
  return health.server.too_busy
    ? { state: "fix", text: "The server is busy, so answers may come late" }
    : { state: "ok", text: "Server has room for a meeting" };
}

/** What's only about a call, what the lines above say already, and what's made when the meeting starts. */
const CALL = ["room", "call"];
const ELSEWHERE = [...CALL, "meet-hand", "program", "microphone", "connection", "load", "memory"];

/** The page's address only matters for its microphone, and a call doesn't use that. */
const isMissing = ({ name, state }: ServiceHealth, place: MeetingMode) =>
  state === "down" && !ELSEWHERE.includes(name) && !(place === "meet" && name === "address");

/**
 * What a meeting needs besides: the ready check that was asked for, with what's newer from the live connection. Only
 * what doesn't work is said, but a call always shows its room, and its sound once the agent's browser is in one.
 */
export function serviceChecks(place: MeetingMode, asked: ServiceHealth[], health: Health | null): Check[] {
  const all = new Map([...asked, ...(health?.services ?? [])].map((one) => [one.name, one]));
  const inCall = (one: ServiceHealth) => one.name !== "call" || one.state !== "off";
  const call = place === "meet" ? CALL.flatMap((name) => all.get(name) ?? []).filter(inCall) : [];
  const down = [...all.values()].filter((one) => isMissing(one, place));
  return [...call, ...down].map(({ label, state, note }) => ({
    state: state === "ok" ? "ok" : note || state !== "off" ? "fix" : "wait",
    label,
    text: note || (state === "ok" ? "" : state === "off" ? "Not there yet" : "Doesn’t work right now"),
  }));
}

function Line({ check }: { check: Check }) {
  if (check.state === "ok")
    return (
      <li className="good">
        <Icon name="check" />
        {check.label ?? check.text}
      </li>
    );
  // What's wrong is one short line, and how to fix it opens under it.
  if (check.label)
    return (
      <li className={check.state}>
        <details>
          <summary>
            <Icon name={check.state === "fix" ? "warning" : "check"} />
            <b>{check.label}</b>
            <Icon name="caret-right" />
          </summary>{" "}
          <span className="how">
            <Note text={check.text} />
          </span>
        </details>
      </li>
    );
  return (
    <li className={check.state}>
      <Icon name={check.state === "fix" ? "warning" : "check"} />
      <span>{check.text}</span>
    </li>
  );
}

/** Only what's wrong, or one line when nothing is. */
export function inShort(checks: Check[], asked: boolean): Check[] {
  const wrong = checks.filter((one) => one.state !== "ok");
  if (wrong.length > 0) return wrong;
  return [asked ? { state: "ok", text: "Everything is ready" } : { state: "wait", text: "Checking what it needs…" }];
}

interface Props {
  live: Live;
  place: MeetingMode;
}
interface AtTable {
  state: MicrophoneState;
  meter: RefObject<HTMLElement | null>;
  onOpen: () => void;
}

export function Ready({ live, place, microphone, short = false }: Props & { microphone?: AtTable; short?: boolean }) {
  const [again, setAgain] = useState(0);
  // It tries the keys of the services, so it's asked once, and again only when somebody wants it.
  const { value: asked, failed } = useSaved<ServiceHealth[]>(
    live.ready && place !== "recording" ? "/api/ready" : null,
    again,
  );
  const services = serviceChecks(place, asked ?? [], live.health);
  const checks = [connectionCheck(live), serverCheck(live.health), ...services];
  const shown = short ? inShort(checks, asked !== undefined || failed) : checks;
  const hearing = place === "table" && microphone ? microphoneCheck(microphone.state) : null;
  const toFix = shown.filter((one) => one.state === "fix").length + (hearing?.state === "fix" ? 1 : 0);
  const checkAgain = asked?.some((one) => isMissing(one, place)) && (
    <button className="link" type="button" onClick={() => setAgain(again + 1)}>
      Check again
    </button>
  );
  // What works comes first and in short, then what doesn't, one line each.
  const inOrder = [...shown.filter((one) => one.state === "ok"), ...shown.filter((one) => one.state !== "ok")];
  return (
    <ul className="ready" aria-label="Ready to start">
      {!short && (
        <li className="head">
          <b>Ready check</b>
          {checkAgain}
          <span className={toFix > 0 ? "count" : "count none"}>{toFix > 0 ? `${toFix} to fix` : "All set"}</span>
        </li>
      )}
      {place === "table" && microphone && (
        <>
          <Microphone {...microphone} />
          <Speaker />
        </>
      )}
      {inOrder.map((one) => (
        <Line key={one.label ?? one.text} check={one} />
      ))}
      {short && checkAgain && <li className="again">{checkAgain}</li>}
    </ul>
  );
}

function Microphone({ state, meter, onOpen }: AtTable) {
  const open = state === "quiet" || state === "heard";
  const check = microphoneCheck(state);
  return (
    <li className={check.state === "ok" || open ? "try" : `try ${check.state}`}>
      {open || state === "unasked" ? (
        <Icon name="microphone" />
      ) : (
        <Icon name={check.state === "fix" ? "warning" : "check"} />
      )}
      {state === "unasked" || state === "missing" ? (
        <button className="link" type="button" onClick={onOpen}>
          {check.text}
        </button>
      ) : (
        check.text
      )}
      {open && (
        <span className="meter" aria-hidden="true">
          <i ref={meter} />
        </span>
      )}
    </li>
  );
}

function Speaker() {
  const [played, setPlayed] = useState<boolean | null>(null);
  return (
    <li className="try">
      <Icon name="speaker-high" />
      <button className="link" type="button" onClick={() => void chime().then(setPlayed)}>
        {played === null
          ? "Play a test sound"
          : played
            ? "Play it again"
            : "No sound. Check the speaker, then try again"}
      </button>
    </li>
  );
}
