// What's asked before a meeting, on every page that can start one.

import { brand } from "@buildberry/contracts";
import { useState } from "react";
import { Icon } from "@/components/shared/icon";
import { clock, weekday } from "@/lib/words";

/** A meeting that nobody named is named after its day. */
export const titleToday = (now = new Date()) => {
  const offset = -now.getTimezoneOffset();
  const local = new Date(now.getTime() + offset * 60_000).toISOString().slice(0, 19);
  return `Meeting on ${weekday(`${local}+00:00`)}`;
};

export function About({ value, hint, onChange }: { value: string; hint: string; onChange: (value: string) => void }) {
  return (
    <div className="field">
      <label htmlFor="about">It’s about</label>
      <input
        id="about"
        autoComplete="off"
        placeholder={hint}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

export function People({ people, onChange }: { people: string[]; onChange: (people: string[]) => void }) {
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

/** What everybody in the meeting has to hear first. */
export function ReadAloud() {
  return (
    <p>
      <small>Read this aloud first</small>“{brand.agent.name} is an AI agent. It records this meeting and writes down
      our decisions. Is everyone okay with that?”
    </p>
  );
}

interface OnNowProps {
  heading?: string;
  title: string;
  since: string;
  onOpen: () => void;
}

/** A meeting that's on has the place of the setup, because only one can be. */
export function OnNow({ heading = "A meeting is on", title, since, onOpen }: OnNowProps) {
  return (
    <>
      <h1>{heading}</h1>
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
