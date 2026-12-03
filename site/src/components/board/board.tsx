"use client";

import type { CardId, QuestionId, RequestId } from "@buildberry/contracts";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useScreens } from "@/components/screens/screens";
import { isOn, type Live } from "@/lib/live";
import { type AskProgram, useRecords } from "@/lib/use-live";
import { AgentBar } from "./agent-bar";
import { useAwake } from "./awake";
import { useChime } from "./chime";
import { MicrophoneLine } from "./microphone";
import { Moves } from "./moves";
import { Record } from "./record";
import { type Here, numberOfCard, PLACES, sceneOf } from "./scene";
import { PointView, SlotView } from "./stage";
import { Talk } from "./talk";

interface Props {
  live: Live;
  readOnly?: boolean;
  /** Where the board opens, and what it marks for a moment. */
  card?: CardId | null;
  ask: (asked: Parameters<AskProgram>[0]) => RequestId | undefined;
  onLeave: () => void;
}

/** How long "Ask away" waits for somebody to say the question. */
const ASKING_MS = 15_000;

export function Board({ live, readOnly = false, card = null, ask, onLeave }: Props) {
  const [deleted, setDeleted] = useState(0);
  const records = useRecords(live, deleted);
  const screens = useScreens(live, live.meeting?.id ?? null, deleted);
  const [asking, setAsking] = useState<Here["asking"]>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const [back, setBack] = useState<QuestionId | null>(null);
  const [page, setPage] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [marked, setMarked] = useState<number | null>(null);
  const openPlace = useCallback((place: number | null) => {
    setOpen(place);
    setMarked(null);
  }, []);

  const scene = useMemo(
    () => sceneOf(live, { records, asking, typed, back, page }),
    [live, records, asking, typed, back, page],
  );
  useChime(live);
  useAwake(isOn(live) && !readOnly);

  // The agent has the question, or nobody asked one.
  const busy = live.agent === "thinking" || live.agent === "speaking";
  useEffect(() => {
    if (busy) setAsking(null);
  }, [busy]);
  useEffect(() => {
    if (asking !== "aloud") return;
    const timer = setTimeout(() => setAsking(null), ASKING_MS);
    return () => clearTimeout(timer);
  }, [asking]);
  const answers = live.answers.length;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new answer is what ends the wait for it.
  useEffect(() => setTyped(null), [answers]);
  // A new item brings the record back to its last page.
  const places = scene.rows.length;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new place is what turns the page.
  useEffect(() => setPage(null), [places]);
  const wanted = card === null ? 0 : numberOfCard(live, card);
  useEffect(() => {
    if (wanted === 0) return;
    setPage(Math.floor((wanted - 1) / PLACES));
    setMarked(wanted);
  }, [wanted]);
  const unmark = useCallback(() => setMarked(null), []);

  const { slot } = scene;
  const up = slot?.kind === "hand" || slot?.kind === "answer" || slot?.kind === "clash";
  return (
    <Moves scene={scene} className={`live${up ? " up" : ""}`}>
      <main className="stage">
        <AgentBar live={live} look={scene.agent} readOnly={readOnly} asking={asking} ask={ask} onAsking={setAsking} />
        {!readOnly && <MicrophoneLine live={live} />}
        {live.refused && (
          <p className="refused" role="alert" key={live.refused.request}>
            {live.refused.message}
          </p>
        )}
        <PointView point={scene.point} />
        {slot && (!readOnly || (slot.kind !== "question" && slot.kind !== "clash")) && (
          <SlotView
            slot={slot}
            live={live}
            behind={scene.agent.behind}
            ask={ask}
            onAnswered={() => setBack(null)}
            onTyped={(text) => {
              ask({ type: "ask", text });
              setTyped(text);
              setAsking(null);
            }}
            onStopAsking={() => setAsking(null)}
          />
        )}
        {isOn(live) && (
          <Talk
            lines={scene.talk}
            people={live.meeting?.people ?? []}
            readOnly={readOnly || scene.agent.behind}
            ask={ask}
          />
        )}
      </main>
      <Record
        live={live}
        scene={scene}
        screens={screens}
        readOnly={readOnly}
        open={open}
        marked={marked}
        onMarked={unmark}
        ask={ask}
        onOpen={openPlace}
        onPage={setPage}
        onBack={(row) => setBack(row.waiting?.id ?? null)}
        onLeave={onLeave}
        onVoicesDeleted={() => setDeleted(deleted + 1)}
      />
    </Moves>
  );
}
