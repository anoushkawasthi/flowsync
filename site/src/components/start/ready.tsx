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

/**
 * What a meeting needs besides: the ready check that was asked for, with what's newer from the live connection. Only
 * what doesn't work is said, but a call always shows its two lines, because somebody has to open it first.
 */
export function serviceChecks(place: MeetingMode, asked: ServiceHealth[], health: Health | null): Check[] {
  const all = new Map([...asked, ...(health?.services ?? [])].map((one) => [one.name, one]));
  const call = place === "meet" ? CALL.flatMap((name) => all.get(name) ?? []) : [];
  const down = [...all.values()].filter((one) => one.state === "down" && !ELSEWHERE.includes(one.name));
  return [...call, ...down].map(({ label, state, note }) => ({
    state: state === "ok" ? "ok" : note || state !== "off" ? "fix" : "wait",
    label,
    text: note || (state === "ok" ? "" : state === "off" ? "Not there yet" : "Doesn’t work right now"),
  }));
}

function Line({ check }: { check: Check }) {
  return (
    <li className={check.state === "ok" ? undefined : check.state}>
      <Icon name={check.state === "fix" ? "warning" : "check"} />
      {check.label ? (
        <span>
          <b>{check.label}</b> <Note text={check.text} />
        </span>
      ) : (
        check.text
      )}
    </li>
  );
}

interface Props {
  live: Live;
  place: MeetingMode;
  microphone: MicrophoneState;
  meter: RefObject<HTMLElement | null>;
  onOpenMicrophone: () => void;
}

export function Ready({ live, place, microphone, meter, onOpenMicrophone }: Props) {
  const atTable = place === "table";
  const [again, setAgain] = useState(0);
  // It tries the keys of the services, so it's asked once, and again only when somebody wants it.
  const { value: asked } = useSaved<ServiceHealth[]>(live.ready && place !== "recording" ? "/api/ready" : null, again);
  const services = serviceChecks(place, asked ?? [], live.health);
  const open = microphone === "quiet" || microphone === "heard";
  const check = microphoneCheck(microphone);
  return (
    <ul className="ready" aria-label="Ready to start">
      {atTable && (
        <li key="microphone" className={check.state === "ok" || open ? undefined : check.state}>
          {open || microphone === "unasked" ? (
            <Icon name="microphone" />
          ) : (
            <Icon name={check.state === "fix" ? "warning" : "check"} />
          )}
          {microphone === "unasked" || microphone === "missing" ? (
            <button className="link" type="button" onClick={onOpenMicrophone}>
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
      )}
      {atTable && <Speaker />}
      <Line check={connectionCheck(live)} />
      <Line check={serverCheck(live.health)} />
      {services.map((one) => (
        <Line key={one.label} check={one} />
      ))}
      {asked?.some((one) => one.state === "down" && !ELSEWHERE.includes(one.name)) && (
        <li className="again">
          <button className="link" type="button" onClick={() => setAgain(again + 1)}>
            Check again
          </button>
        </li>
      )}
    </ul>
  );
}

function Speaker() {
  const [played, setPlayed] = useState<boolean | null>(null);
  return (
    <li>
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
