"use client";

import { brand, type Meeting } from "@buildberry/contracts";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Bar } from "@/components/shared/bar";
import { Ready } from "@/components/start/ready";
import { About, OnNow, People, ReadAloud, titleToday } from "@/components/start/setup";
import { arrive, leave } from "@/lib/motion";
import { useLive, useSaved } from "@/lib/use-live";
import { callScene, codeOf, isCall, stepName } from "./call";
import { CallField } from "./field";
import { Turns } from "./turns";
import { useCall } from "./use-call";
import { Way } from "./way";

const AGENT = brand.agent.name;

/** `/meet?call=<link>` is the page beside a Google Meet call. It's made for a narrow panel. */
export function MeetPage() {
  const router = useRouter();
  const link = useSearchParams().get("call")?.trim() ?? "";
  const { live } = useLive();
  const call = useCall(live, isCall(link));
  const scene = callScene(link, live, call);
  const way = scene.kind === "way" ? scene.way : scene.kind === "board" ? call.went : null;
  const root = useRef<HTMLDivElement>(null);
  const { value: meetings } = useSaved<Meeting[]>(live.ready ? "/api/meetings" : null, live.connected);
  const last = meetings?.[0];
  const [title, setTitle] = useState("");
  const [names, setNames] = useState<string[] | null>(null);
  const people = names ?? last?.people ?? [];
  const there = live.features.includes("meet");
  const off = !live.connected || !there;

  useLayoutEffect(() => {
    if (root.current) arrive(root.current, "meet");
  }, []);
  useEffect(() => router.prefetch("/board"), [router]);

  const toBoard = useCallback(() => {
    leave("meet");
    router.replace("/board");
  }, [router]);
  const isOnHere = scene.kind === "board";
  useEffect(() => {
    if (isOnHere) toBoard();
  }, [isOnHere, toBoard]);

  const bring = (event?: FormEvent) => {
    event?.preventDefault();
    call.bring({ call: link, title: title.trim() || titleToday(), people, words: last?.words ?? [] });
  };

  return (
    <div className="site meet" ref={root}>
      <Turns className="stage start" scene={stepName(way, scene.kind)}>
        <Bar on="meet" />
        {scene.kind === "link" && <WhichCall wrong={scene.wrong} />}
        {scene.kind === "other" && (
          <OnNow heading="Another meeting is on" title={scene.title} since={scene.since} onOpen={toBoard} />
        )}
        {way && <Way way={way} live={live} call={call} onAgain={bring} />}
        {scene.kind === "form" && (
          <form onSubmit={bring}>
            <h1>Bring {AGENT} into your call</h1>
            <p className="code">Google Meet, {codeOf(link)}</p>
            <About value={title} hint="Order tracking" onChange={setTitle} />
            <People people={people} onChange={setNames} />
            <Ready short live={live} place="meet" />
            <section className={`slot agree${off ? " quiet" : ""}`}>
              <i className="bg" />
              <ReadAloud />
              <button className={off ? "btn" : "btn y"} type="submit" disabled={off || call.asking}>
                {call.asking ? "Starting…" : "Everyone agreed, start"}
              </button>
              {(call.refused || call.lost) && (
                <span className="wrong" role="alert">
                  {call.refused ?? `${AGENT} isn’t on its way any more. Start again.`}
                </span>
              )}
            </section>
          </form>
        )}
        {scene.kind === "connecting" && <Connecting lost={!live.connected && live.ready} />}
      </Turns>
    </div>
  );
}

function Connecting({ lost }: { lost: boolean }) {
  return (
    <p className="nothing" aria-live="polite">
      {lost ? `Can’t reach ${brand.product.name}. Trying again.` : ""}
    </p>
  );
}

/** Without a call there's nothing to bring the agent into, so this asks for its link. */
function WhichCall({ wrong }: { wrong: boolean }) {
  const router = useRouter();
  const [link, setLink] = useState("");
  const [tried, setTried] = useState(false);
  const bad = tried && !isCall(link.trim());
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (isCall(link.trim())) router.replace(`/meet?call=${encodeURIComponent(link.trim())}`);
      }}
    >
      <h1>Which call is it?</h1>
      <CallField
        value={link}
        wrong={bad || (wrong && !tried)}
        onChange={(value) => {
          setLink(value);
          setTried(false);
        }}
      />
      <button className="btn y go" type="submit">
        Go on
      </button>
    </form>
  );
}
