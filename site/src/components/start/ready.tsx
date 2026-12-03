// The ready check: what a meeting needs, checked by itself. A line only asks for something if it's wrong.

import { brand, type Health } from "@buildberry/contracts";
import { type RefObject, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { chime } from "@/lib/chime";
import type { Live } from "@/lib/live";
import type { MicrophoneState } from "./microphone";

type Check = { state: "ok" | "wait" | "fix"; text: string };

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

/** The services that don't work, in the program's own words. */
export const serviceChecks = (health: Health | null): Check[] =>
  (health?.services ?? [])
    .filter((one) => one.state === "down")
    .map((one) => ({ state: "fix", text: one.note || `${one.label} doesn’t work right now` }));

function Line({ check }: { check: Check }) {
  return (
    <li className={check.state === "ok" ? undefined : check.state}>
      <Icon name={check.state === "fix" ? "warning" : "check"} />
      {check.text}
    </li>
  );
}

interface Props {
  live: Live;
  atTable: boolean;
  microphone: MicrophoneState;
  meter: RefObject<HTMLElement | null>;
  onOpenMicrophone: () => void;
}

export function Ready({ live, atTable, microphone, meter, onOpenMicrophone }: Props) {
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
      {serviceChecks(live.health).map((one) => (
        <Line key={one.text} check={one} />
      ))}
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
