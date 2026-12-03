"use client";

import { brand, type Feature, type Meeting, type MeetingMode, type RequestId } from "@buildberry/contracts";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Bar } from "@/components/shared/bar";
import { Icon, type IconName } from "@/components/shared/icon";
import { isOn } from "@/lib/live";
import { arrive, type Before, before, leave, place as movePlace } from "@/lib/motion";
import type { SoundProblem } from "@/lib/sound/table";
import { useLive, useSaved } from "@/lib/use-live";
import { useSound } from "@/lib/use-sound";
import { clock, weekday } from "@/lib/words";
import { useMicrophone } from "./microphone";
import { Past } from "./past";
import { Ready } from "./ready";
import { TheCall } from "./the-call";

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
}

/** A meeting that nobody named is named after its day. */
export const titleToday = (now = new Date()) => {
  const offset = -now.getTimezoneOffset();
  const local = new Date(now.getTime() + offset * 60_000).toISOString().slice(0, 19);
  return `Meeting on ${weekday(`${local}+00:00`)}`;
};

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

  const last = meetings?.[0];
  const title = draft.title ?? "";
  const people = draft.people ?? last?.people ?? [];
  const words = draft.words ?? last?.words.join(", ") ?? "";
  const file = recording ?? recordings?.[0] ?? null;
  const past = meetings?.filter((one) => one.length !== null);

  const refused = live.refused?.request === asked ? live.refused : null;
  const starting = sound.state === "opening" || (asked !== null && !refused);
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

  const start = async (event?: FormEvent, name?: string, takeOver = false) => {
    event?.preventDefault();
    const mode = name ? "recording" : (place ?? "table");
    setProblem(null);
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
  const off = !live.connected || starting || (place === "table" && stuck) || (place === "recording" && file === null);
  const elsewhere = problem?.because === "in_use" || problem?.because === "taken_over";

  return (
    <div className="site" ref={root}>
      <main className="stage start">
        <Bar />
        {on && !starting ? (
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
                {place === "meet" && <TheCall />}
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
                <div className="field">
                  <label htmlFor="about">It’s about</label>
                  <input
                    id="about"
                    autoComplete="off"
                    placeholder={place === "recording" ? (file ?? "") : "Order tracking"}
                    value={title}
                    onChange={(event) => setDraft({ ...draft, title: event.target.value })}
                  />
                </div>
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
              <Ready
                live={live}
                place={place}
                microphone={microphone}
                meter={meter}
                onOpenMicrophone={() => void open()}
              />
            </div>
            <section className={`slot agree${off && !starting ? " quiet" : ""}`}>
              <i className="bg" />
              {place !== "recording" ? (
                <p>
                  <small>Read this aloud first</small>“{AGENT} is an AI agent. It records this meeting and writes down
                  our decisions. Is everyone okay with that?”
                </p>
              ) : (
                <p>
                  <small>{file ?? "A recording"}</small>It plays at its own speed, and the board fills as if it were
                  live.
                </p>
              )}
              <button className={off ? "btn" : "btn y"} type="submit" disabled={off}>
                {starting ? "Starting…" : place === "recording" ? "Play it" : "Everyone agreed, start"}
              </button>
              {(refused || problem) && (
                <span className="wrong" role="alert">
                  {refused?.message ?? problem?.message}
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
      </main>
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
      </aside>
    </div>
  );
}

function OnNow({ title, since, onOpen }: { title: string; since: string; onOpen: () => void }) {
  return (
    <>
      <h1>A meeting is on</h1>
      <section className="slot on-now agree">
        <i className="bg" />
        <p>
          <small>Since {clock(since)}</small>
          {title}
        </p>
        <button className="btn y" type="button" onClick={onOpen}>
          Open the board
        </button>
      </section>
    </>
  );
}

function People({ people, onChange }: { people: string[]; onChange: (people: string[]) => void }) {
  const [name, setName] = useState("");
  const add = () => {
    const there = name.trim();
    if (there && !people.includes(there)) onChange([...people, there]);
    setName("");
  };
  return (
    <div className="field">
      <label htmlFor="who">Who’s here</label>
      <ul className="names">
        {people.map((one) => (
          <li key={one}>
            {one}
            <button
              type="button"
              aria-label={`Remove ${one}`}
              onClick={() => onChange(people.filter((who) => who !== one))}
            >
              <Icon name="x" />
            </button>
          </li>
        ))}
        <li>
          <input
            id="who"
            autoComplete="off"
            placeholder="Add a name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            onBlur={add}
            onKeyDown={(event) => {
              if (event.key !== "Enter" && event.key !== ",") return;
              event.preventDefault();
              add();
            }}
          />
        </li>
      </ul>
    </div>
  );
}
