import { brand, type Health, type Meeting } from "@buildberry/contracts";
import Link from "next/link";
import { type CSSProperties, Fragment, type ReactNode, useId, useRef } from "react";
import { type Doing, Mark as Moving, mix, STILL } from "@/components/board/mark";
import { PointView } from "@/components/board/stage";
import { Mark } from "@/components/shared/bar";
import { Icon, type IconName } from "@/components/shared/icon";
import { Words } from "@/components/shared/title";
import { EMPTY, type Live } from "@/lib/live";
import { PullRequest } from "./pull-request";
import { PLACES_SHOWN, type Shot, type TalkLine, type TourSlot } from "./story";

const AGENT = brand.agent.name;
const HIGH = 96;

const HEARING: Live = {
  ...EMPTY,
  connected: true,
  meeting: { length: null } as Meeting,
  health: { sound: { state: "connected", level: 0.55, behind: 0 } } as Health,
};

interface Props {
  shot: Shot;
  still: boolean;
  said?: number;
}

/** The three ways the start page offers, with its icons and words. */
const WAYS: { icon: IconName; name: string; what: string }[] = [
  { icon: "users-three", name: "At the table", what: "This laptop listens and speaks" },
  { icon: "video-camera", name: "Google Meet", what: `${AGENT} joins your call` },
  { icon: "waveform", name: "A recording", what: "Play a sound file into a board" },
];

/** What the earlier scenes showed, said once more beside the button. */
const PROMISES = ["A person says what’s final", `${AGENT} speaks only when called on`, "No merge is ever blocked"];

export function Picture({ shot, still, said = 1 }: Props) {
  if (shot.view === "start") {
    return (
      <div className="tour-picture live start-view">
        {/* The step's own words already say all this, so a screen reader only hears the button. */}
        <span className="face start-face" aria-hidden="true">
          <b />
          <b />
          <b />
        </span>
        <div className="invite" aria-hidden="true">
          <p className="kicker">Your next meeting</p>
          <p className="call">Bring {AGENT} along. Every decision stays.</p>
          <p className="pitch">Pick how {AGENT} hears the meeting. The board fills in as you talk.</p>
        </div>
        <ul className="ways" aria-hidden="true">
          {WAYS.map((way) => (
            <li key={way.name}>
              <span className="way-icon">
                <Icon name={way.icon} />
              </span>
              <strong>{way.name}</strong>
              <span>{way.what}</span>
            </li>
          ))}
        </ul>
        {/* On a wide screen the tour lays its own button over this place, so the space is kept for it. */}
        <div className="go-place">
          {still && (
            <Link className="btn y go shown" href="/">
              Start a meeting
            </Link>
          )}
          <ul className="promises" aria-hidden="true">
            {PROMISES.map((promise) => (
              <li key={promise}>
                <Icon name="check" />
                {promise}
              </li>
            ))}
          </ul>
        </div>
      </div>
    );
  }
  const up = shot.slot?.kind === "hand" || shot.slot?.kind === "answer";
  return (
    <div className={`tour-picture live ${shot.view}-view${up ? " up" : ""}`} inert aria-hidden="true">
      {shot.view === "talk" && <Talk lines={shot.talk} said={said} />}
      {shot.view === "pull-request" && <PullRequest comment={shot.comment} />}
      {shot.view === "board" && <Board shot={shot} still={still} said={said} />}
    </div>
  );
}

function Board({ shot, still, said }: { shot: Shot; still: boolean; said: number }) {
  return (
    <>
      <div className="stage">
        <Agent face={shot.agent} still={still} />
        <PointView point={shot.point} />
        {shot.slot && <Slot slot={shot.slot} said={said} />}
        <Talk lines={shot.talk} said={1} />
      </div>
      <aside className="rec side">
        <i className="bg" />
        <header>
          <Mark />
          <h2>{shot.meeting.title}</h2>
          <span className="min">{shot.meeting.minutes} min</span>
        </header>
        <ol className="rows">
          {Array.from({ length: PLACES_SHOWN }, (_, i) => {
            const row = shot.rows[i];
            const number = i + 1;
            if (!row) {
              return (
                <li className="free" key={number}>
                  <span className="n">{number}</span>
                </li>
              );
            }
            return (
              <li className={row.look === "wait" ? undefined : row.look} data-place={number} key={number}>
                <span className="n">{number}</span>
                <button className="t" type="button" tabIndex={-1}>
                  <Words title={row.title} />
                </button>
                <span className="end">
                  <span className={`tag ${row.look}`}>
                    <i className="bg" />
                    <b key={row.tag}>{row.tag}</b>
                  </span>
                </span>
              </li>
            );
          })}
        </ol>
      </aside>
    </>
  );
}

const WORDS = { listening: "Listening", hand: "Hand up", speaking: "Speaking" };

function Agent({ face, still }: { face: Shot["agent"]; still: boolean }) {
  const beside = useRef<HTMLDivElement>(null);
  const room = face === "speaking" && still ? roomOf("speaking") : 0;
  return (
    <section className="agent">
      <span className="disc">
        {face === "hand" ? (
          <span className="face hand">
            <Icon name="hand-palm" />
          </span>
        ) : still ? (
          <StillMark doing={face} />
        ) : (
          <Moving doing={face} live={HEARING} beside={beside} />
        )}
      </span>
      <div
        className="doing"
        ref={beside}
        style={room ? { transform: `translateX(calc(var(--mark) * ${room.toFixed(4)}))` } : undefined}
      >
        <p className="state">{WORDS[face]}</p>
        <p className="who">
          {AGENT}, {brand.agent.label}
        </p>
      </div>
    </section>
  );
}

const only = (doing: Doing) => ({ listening: 0, thinking: 0, speaking: 0, [doing]: 1 });

function roomOf(doing: Doing) {
  const { body, apart } = mix(only(doing), STILL);
  return (Math.max(body.wide, HIGH) - HIGH + apart) / HIGH;
}

function StillMark({ doing }: { doing: Doing }) {
  const open = useId();
  const { body, edge, around, parts } = mix(only(doing), STILL);
  const centre = Math.max(body.wide, HIGH) / 2;
  const box = (wide: number, high: number, round: number, x = 0, y = 0) => ({
    x: centre + x - wide / 2,
    y: HIGH / 2 + y - high / 2,
    width: wide,
    height: high,
    rx: round,
  });
  const cut = edge - 1;
  const inner = Math.max(body.high - 2 * cut, 0);
  const hole = box(inner && Math.max(body.wide - 2 * cut, 0), inner, Math.max(body.round - cut, 0));
  const bars = (prefix: string) =>
    parts
      .map((part, place) => ({ ...part, place }))
      .map((part) => (
        <rect
          key={`${prefix}${part.place}`}
          {...box(part.wide, part.high, Math.min(part.wide, part.high) / 2, part.x, part.y)}
        />
      ));
  return (
    <svg className={`face moving ${doing}`} viewBox={`0 0 ${HIGH} ${HIGH}`} aria-hidden="true">
      <rect className="around" {...box(body.wide + 2 * around, body.high + 2 * around, body.round + around)} />
      <rect className="around" {...box(body.wide + around, body.high + around, body.round + around / 2)} />
      <rect className="body" {...box(body.wide, body.high, body.round)} />
      <g className="on">{bars("on")}</g>
      <rect className="hole" {...hole} />
      <clipPath id={open}>
        <rect {...hole} />
      </clipPath>
      <g clipPath={`url(#${open})`}>{bars("in")}</g>
    </svg>
  );
}

function Slot({ slot, said }: { slot: TourSlot; said: number }) {
  const quiet = slot.kind === "settled";
  return (
    <section className={`slot${quiet ? " quiet" : ""}`}>
      <i className="bg" />
      {inside(slot, said)}
    </section>
  );
}

function inside(slot: TourSlot, said: number): ReactNode {
  switch (slot.kind) {
    case "question":
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <p className="q">Final, or just an idea?</p>
          <div className="set">
            <span className="btn y">Final</span>
            <span className="btn g">Just an idea</span>
            <span className="btn g">Not a decision</span>
          </div>
        </>
      );
    case "settled":
      return (
        <>
          <p className="q">{slot.text}</p>
          <div className="set">
            <span className="btn">
              <Icon name="arrow-u-up-left" />
              Undo
            </span>
          </div>
        </>
      );
    case "hand":
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <h2>
            <Words title={slot.title} />
          </h2>
          <div className="set">
            <span className="btn k">Call on {AGENT}</span>
            <span className="btn c">Not now</span>
          </div>
        </>
      );
    case "answer": {
      const words = placed(slot.text);
      const spoken = Math.round(said * words.length);
      return (
        <>
          <p className="rule">{slot.rule}</p>
          <p className="speech">
            {words.map(({ word, place }) => (
              <Fragment key={place}>
                <span className={place < spoken ? undefined : "later"}>{word}</span>{" "}
              </Fragment>
            ))}
          </p>
          <p className="from">
            From{" "}
            <span data-title="">
              {placed(slot.from.text).map(({ word, place, last }) => (
                <Fragment key={place}>
                  <span data-w="">{word}</span>
                  {!last && " "}
                </Fragment>
              ))}
            </span>
            , {slot.day}
          </p>
          <div className="set">
            <span className="btn k">
              <Icon name="stop" />
              Stop
            </span>
          </div>
        </>
      );
    }
  }
}

const placed = (text: string) =>
  text.split(" ").map((word, place, all) => ({ word, place, last: place === all.length - 1 }));

function Talk({ lines, said }: { lines: TalkLine[]; said: number }) {
  const all = lines.reduce((sum, line) => sum + line.words.split(" ").length, 0);
  const reached = said * all;
  let before = 0;
  return (
    <div className="talk" data-fly="talk">
      <dl>
        {lines.map((line) => {
          const words = placed(line.words);
          const unsaid = before > 0 && before >= reached ? "unsaid" : undefined;
          before += words.length;
          return (
            <div key={line.words}>
              <dt className={unsaid}>{line.who}</dt>
              <dd>
                {words.map(({ word, place }) => (
                  <Fragment key={place}>
                    <span className={unsaid} style={{ "--w": place } as CSSProperties}>
                      {word}
                    </span>{" "}
                  </Fragment>
                ))}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}
