"use client";

import type { BringIn, CallState } from "@buildberry/contracts";
import { useCallback, useEffect, useRef, useState } from "react";
import { shortId } from "@/lib/connection";
import { isOn, type Live } from "@/lib/live";
import { type Going, isGoing, isWaiting, type Known } from "./call";

/** How often the program is asked while the agent is on its way, and while only the call's name is missing. */
const AGAIN_MS = 700;
const SLOWLY_MS = 3_000;

const CANT_ASK = "That didn’t arrive. Check the connection, then try again.";

async function ask(path: string, init?: RequestInit): Promise<CallState> {
  const answer = await fetch(path, init);
  const body = await answer.json().catch(() => null);
  if (!answer.ok) throw new Refused(typeof body?.detail === "string" ? body.detail : CANT_ASK);
  return body;
}
class Refused extends Error {}

export interface TheCall extends Known {
  /** The last way that led on, for the page to keep until the board is there. */
  went: Going | null;
  /** The program is being asked, so a second press does nothing. */
  asking: boolean;
  refused: string | null;
  bring: (wish: Omit<BringIn, "request" | "everyone_agreed">) => void;
  stop: () => void;
  /** Go back from a problem to what was filled in. */
  back: () => void;
}

/** The agent's way into a call, as the program tells it. `wanted` is false while no page needs to know. */
export function useCall(live: Live, wanted = true): TheCall {
  const [state, setState] = useState<CallState | null>(null);
  const [mine, setMine] = useState<string | null>(null);
  const [went, setWent] = useState<Going | null>(null);
  const [lost, setLost] = useState(false);
  const [asking, setAsking] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  // An answer that was asked for before a newer one doesn't count.
  const turn = useRef(0);
  const going = useRef<string | null>(null);

  const take = useCallback((next: CallState) => {
    setState(next);
    const { way } = next;
    if (isGoing(way)) {
      setMine(way.request);
      setWent(way);
      setLost(false);
    } else if (going.current && !way && !next.on) setLost(true);
    going.current = isGoing(way) ? way.request : null;
  }, []);

  const change = useCallback(
    async (path: string, init: RequestInit) => {
      turn.current += 1;
      setAsking(true);
      setRefused(null);
      setLost(false);
      try {
        take(await ask(path, init));
      } catch (problem) {
        setRefused(problem instanceof Refused ? problem.message : CANT_ASK);
      }
      turn.current += 1;
      setAsking(false);
    },
    [take],
  );

  const waiting = isWaiting(live, state);
  const on = isOn(live);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a meeting that begins or ends is another reason to ask.
  useEffect(() => {
    if (!wanted || !live.connected) return;
    let timer: ReturnType<typeof setTimeout>;
    let left = false;
    const look = async () => {
      const asked = turn.current;
      const next = await ask("/api/call").catch(() => null);
      if (left) return;
      if (next && asked === turn.current) take(next);
      if (waiting) timer = setTimeout(look, next && !isGoing(next.way) ? SLOWLY_MS : AGAIN_MS);
    };
    void look();
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [wanted, live.connected, waiting, on, take]);

  return {
    state,
    mine,
    went,
    lost,
    asking,
    refused,
    bring: (wish) => {
      const request = shortId();
      setMine(request);
      const body = JSON.stringify({ ...wish, request, everyone_agreed: true } satisfies BringIn);
      void change("/api/call", { method: "POST", headers: { "Content-Type": "application/json" }, body });
    },
    stop: () => {
      going.current = null;
      if (state?.way) void change(`/api/call/${encodeURIComponent(state.way.request)}`, { method: "DELETE" });
    },
    back: () => setMine(null),
  };
}
