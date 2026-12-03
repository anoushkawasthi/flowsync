"use client";

import { brand, type Feature, type Meeting, type MeetingMode, type RequestId } from "@buildberry/contracts";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { isCall, isGoing, stepName, wayOf } from "@/components/call/call";
import { CallField } from "@/components/call/field";
import { Turns } from "@/components/call/turns";
import { useCall } from "@/components/call/use-call";
import { ItsBrowser, Way } from "@/components/call/way";
import { Bar } from "@/components/shared/bar";
import { Icon, type IconName } from "@/components/shared/icon";
import { isOn } from "@/lib/live";
import { arrive, type Before, before, leave, place as movePlace } from "@/lib/motion";
import type { SoundProblem } from "@/lib/sound/table";
import { useLive, useSaved } from "@/lib/use-live";
import { useSound } from "@/lib/use-sound";
import { useMicrophone } from "./microphone";
import { Past } from "./past";
import { connectionCheck, microphoneCheck, Ready } from "./ready";
import { About, OnNow, People, ReadAloud, titleToday } from "./setup";

const AGENT = brand.agent.name;

const PLACES: { id: MeetingMode; needs: Feature; icon: IconName; name: string; what: string }[] = [
  { id: "table", needs: "table", icon: "users-three", name: "At the table", what: "This laptop listens and speaks" },
  { id: "meet", needs: "meet", icon: "video-camera", name: "Google Meet", what: `${AGENT} joins your call` },
  {
    id: "recording",
    needs: "recordings",
    icon: "waveform",
    name: "A recording",
    what: "Play a sound file into a board",
  },
];

/** What's typed before the meeting. A field that nobody touched shows what it was last time. */
interface Draft {
  title?: string;
  people?: string[];
  words?: string;
  call?: string;
}

export const splitWords = (words: string) => [
  ...new Set(
    words
      .split(",")
      .map((word) => word.trim())
      .filter(Boolean),
  ),
];

export function Start() {
  const router = useRouter();
  const { live, ask } = useLive();
  const root = useRef<HTMLDivElement>(null);
  const meter = useRef<HTMLElement>(null);
  const was = useRef<Before | null>(null);
  const on = isOn(live);
  const { value: meetings, failed } = useSaved<Meeting[]>(
    live.ready ? "/api/meetings" : null,
    `${live.connected} ${live.meeting?.id} ${on}`,
  );
  const places = PLACES.filter((one) => live.features.includes(one.needs));
  const [chosen, setChosen] = useState<MeetingMode | null>(null);
  const place = places.find((one) => one.id === chosen)?.id ?? places[0]?.id ?? null;
  const { value: recordings } = useSaved<string[]>(
    live.features.includes("recordings") ? "/api/recordings" : null,
    live.connected,
  );
  const [recording, setRecording] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const [asked, setAsked] = useState<RequestId | null>(null);
  const { sound, table } = useSound();
  const [problem, setProblem] = useState<SoundProblem | null>(null);

  const call = useCall(live, live.features.includes("meet"));
  // It came, and its meeting is the one that's on.
  const came = on && call.went !== null && call.state?.on?.meeting === live.meeting?.id;
  const way = wayOf(call, null) ?? (came ? call.went : null);
  const [badLink, setBadLink] = useState<"wrong" | "none" | null>(null);

  const last = meetings?.[0];
  const title = draft.title ?? "";
  const people = draft.people ?? last?.people ?? [];
  const words = draft.words ?? last?.words.join(", ") ?? "";
  const file = recording ?? recordings?.[0] ?? null;
  const past = meetings?.filter((one) => one.length !== null);

  const refused = live.refused?.request === asked ? live.refused : null;
  const coming = isGoing(way);
  const starting = sound.state === "opening" || (asked !== null && !refused) || coming;
  // The check lets go of the microphone once the meeting has it.
  const { state: microphone, open } = useMicrophone(place === "table" && !on && sound.state === "closed", meter);

  const toBoard = useCallback(() => {
    leave("start");
    router.push("/board");
  }, [router]);

  useLayoutEffect(() => {
    if (root.current) arrive(root.current, "start");
  }, []);
  useEffect(() => router.prefetch("/board"), [router]);
  // The meeting this page asked for has begun.
  useEffect(() => {
    if (starting && on) toBoard();
  }, [starting, on, toBoard]);
  // Nobody is listened to when the meeting doesn't start.
  useEffect(() => {
    if (refused) table.close();
  }, [refused, table]);
  // The line slides to the chosen place, from where it was when the place was pressed.
  // biome-ignore lint/correctness/useExhaustiveDependencies: another place is what moves it.
  useLayoutEffect(() => {
    if (root.current && was.current) movePlace(root.current, was.current);
    was.current = null;
  }, [place]);

  const link = draft.call?.trim() ?? "";
  // Somebody may have joined the call by hand, and then its link isn't needed.
  const joined = live.health?.services.some((one) => one.name === "call" && ["ok", "slow"].includes(one.state));
  const toCall = (to = link) =>
    call.bring({ call: to, title: title.trim() || titleToday(), people, words: splitWords(words) });

  const start = async (event?: FormEvent, name?: string, takeOver = false) => {
    event?.preventDefault();
    const mode = name ? "recording" : (place ?? "table");
    setProblem(null);
    if (mode === "meet" && (link !== "" || !joined)) {
      if (isCall(link)) toCall();
      else setBadLink(link === "" ? "none" : "wrong");
      return;
    }
    if (mode === "table" && !(await table.open({ takeOver }))) {
      setProblem(table.now().problem);
      return;
    }
    const request = ask({
      type: "start_meeting",
      mode,
      title: title.trim() || (mode === "recording" ? (name ?? file ?? titleToday()) : titleToday()),
      people,
      words: splitWords(words),
      recording: mode === "recording" ? (name ?? file) : null,
      everyone_agreed: mode !== "recording",
    });
    setAsked(request);
  };

  const stuck = ["refused", "missing", "unsafe"].includes(microphone);
  const off =
    !live.connected ||
    starting ||
    call.asking ||
    (place === "table" && stuck) ||
    (place === "recording" && file === null);
  const wrong =
    refused?.message ??
    problem?.message ??
    (place === "meet"
      ? (call.refused ??
        (badLink === "none"
          ? "Put in the call’s link first."
          : call.lost
            ? `${AGENT} isn’t on its way any more. Start again.`
            : null))
      : null);
  // A start that can't be pressed says why beside it, and not only in the ready check above.
  const why =
    off && !starting && !call.asking
      ? !live.connected
        ? connectionCheck(live).text
        : place === "table" && stuck
          ? microphoneCheck(microphone).text
          : place === "recording" && recordings?.length === 0
            ? "There are no recordings to play yet."
            : null
      : null;
  const elsewhere = problem?.because === "in_use" || problem?.because === "taken_over";

  return (
    <div className="site" ref={root}>
      <Turns className="stage start" scene={stepName(way, on && !starting ? "on" : "form")}>
        <Bar />
        {way ? (
          <Way way={way} live={live} call={call} onAgain={() => toCall(way.call)} />
        ) : on && !starting ? (
          <OnNow title={live.meeting?.title ?? ""} since={live.meeting?.began_at ?? ""} onOpen={toBoard} />
        ) : place === null ? (
          live.ready && (
            <>
              <h1>Meetings</h1>
              <p>This copy of {brand.product.name} has no microphone or recordings, so it only shows meetings.</p>
            </>
          )
        ) : (
          <form onSubmit={start}>
            <h1>Start a meeting</h1>
            <div className="places">
              {places.map((one) => (
                <button
                  key={one.id}
                  type="button"
                  aria-pressed={place === one.id}
                  onClick={() => {
                    if (root.current && place !== one.id) was.current = before(root.current);
                    setChosen(one.id);
                  }}
                >
                  <Icon name={one.icon} />
                  <span>
                    {one.name}
                    <small>{one.what}</small>
                  </span>
                  {place === one.id && <i className="under" />}
                </button>
              ))}
            </div>
            <div className="form">
              <div>
                {place === "meet" && (
                  <CallField
                    value={draft.call ?? ""}
                    wrong={badLink === "wrong"}
                    onChange={(next) => {
                      setDraft({ ...draft, call: next });
                      setBadLink(null);
                    }}
                  >
                    <p className="by-hand">
                      {joined ? "It’s in a call now, so this can stay empty." : "Or join the call there by hand:"}{" "}
                      <ItsBrowser className="link" />
                    </p>
                  </CallField>
                )}
                {place === "recording" && (
                  <div className="field">
                    <span>Recording</span>
                    {recordings?.length === 0 ? (
                      <p>There are no recordings yet.</p>
                    ) : (
                      <div className="recordings">
                        {recordings?.map((name) => (
                          <button
                            key={name}
                            type="button"
                            className="chip"
                            aria-pressed={name === file}
                            onClick={() => setRecording(name)}
                          >
                            {name}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                <About
                  value={title}
                  hint={place === "recording" ? (file ?? "") : "Order tracking"}
                  onChange={(next) => setDraft({ ...draft, title: next })}
                />
                <People people={people} onChange={(next) => setDraft({ ...draft, people: next })} />
                <div className="field">
                  <label htmlFor="words">Listen for</label>
                  <input
                    id="words"
                    autoComplete="off"
                    placeholder="Names and special words, with commas"
                    value={words}
                    onChange={(event) => setDraft({ ...draft, words: event.target.value })}
                  />
                </div>
              </div>
              <Ready live={live} place={place} microphone={{ state: microphone, meter, onOpen: () => void open() }} />
            </div>
            <section className={`slot agree${off && !starting && !call.asking ? " quiet" : ""}`}>
              <i className="bg" />
              {place !== "recording" ? (
                <ReadAloud />
              ) : (
                <p>
                  <small>{file ?? "A recording"}</small>It plays at its own speed, and the board fills as if it were
                  live.
                </p>
              )}
              <button
                className={off ? "btn" : "btn y"}
                type="submit"
                disabled={off}
                aria-describedby={why && !wrong ? "why-not" : undefined}
              >
                {starting || call.asking ? "Starting…" : place === "recording" ? "Play it" : "Everyone agreed, start"}
              </button>
              {why && !wrong && (
                <span className="why" id="why-not">
                  {why}
                </span>
              )}
              {wrong && (
                <span className="wrong" role="alert">
                  {wrong}
                </span>
              )}
              {elsewhere && !starting && (
                <button className="btn" type="button" onClick={() => start(undefined, undefined, true)}>
                  Use this one, and start
                </button>
              )}
            </section>
          </form>
        )}
      </Turns>
      <aside className="rail side">
        <i className="bg" />
        <Past meetings={past} failed={failed} />
        {past?.length === 0 && !on && recordings?.[0] && place !== "recording" && (
          <button
            className="first-play"
            type="button"
            disabled={starting || !live.connected}
            onClick={() => start(undefined, recordings[0])}
          >
            <Icon name="play" />
            Play “{recordings[0]}”
          </button>
        )}
        <Link className="link to-tour" href="/tour" target={sound.state === "closed" ? undefined : "_blank"}>
          What {brand.product.name} does
        </Link>
      </aside>
    </div>
  );
}
