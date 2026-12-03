"use client";

import { brand } from "@buildberry/contracts";
import Link from "next/link";
import { type CSSProperties, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { Mark } from "@/components/shared/bar";
import { Moves } from "./moves";
import { Parts } from "./parts";
import { Picture } from "./picture";
import { describe, restOf, SCENES, STEPS } from "./story";
import { useStep } from "./use-step";

const WIDE = "(min-width: 1101px) and (min-height: 600px)";
const CALM = "(prefers-reduced-motion: reduce)";

function watch(change: () => void) {
  const queries = [matchMedia(WIDE), matchMedia(CALM)];
  for (const query of queries) query.addEventListener("change", change);
  return () => {
    for (const query of queries) query.removeEventListener("change", change);
  };
}
const moving = () => matchMedia(WIDE).matches && !matchMedia(CALM).matches;

export function Tour() {
  const on = useSyncExternalStore(watch, moving, () => false);
  const story = useRef<HTMLOListElement>(null);
  const { step, said } = useStep(story, on);
  const anchor = useRef<{ scene: string; within: number } | null>(null);
  const mode = useRef(on);
  useEffect(() => {
    const keep = () => {
      if (moving() !== mode.current) return;
      const line = window.innerHeight / 2;
      const scenes = story.current ? [...story.current.querySelectorAll<HTMLElement>(":scope > [data-scene]")] : [];
      const here = scenes.find((scene) => {
        const box = scene.getBoundingClientRect();
        return box.top <= line && box.bottom > line;
      });
      const box = here?.getBoundingClientRect();
      anchor.current = here && box ? { scene: here.dataset.scene ?? "", within: (line - box.top) / box.height } : null;
    };
    keep();
    const later = requestAnimationFrame(keep);
    window.addEventListener("scroll", keep, { passive: true });
    window.addEventListener("resize", keep);
    window.addEventListener("load", keep);
    return () => {
      cancelAnimationFrame(later);
      window.removeEventListener("scroll", keep);
      window.removeEventListener("resize", keep);
      window.removeEventListener("load", keep);
    };
  }, []);
  useLayoutEffect(() => {
    if (mode.current === on) return;
    mode.current = on;
    const was = anchor.current;
    const scene = was && story.current?.querySelector<HTMLElement>(`[data-scene="${was.scene}"]`);
    if (!was || !scene) return;
    const box = scene.getBoundingClientRect();
    window.scrollTo(0, window.scrollY + box.top + box.height * was.within - window.innerHeight / 2);
  }, [on]);
  const now = STEPS[step] ?? STEPS[0];
  return (
    <main className="tour" data-mode={on ? "moving" : "still"} data-step={on ? now?.id : undefined}>
      <header className="top">
        <Link className="brand" href="/">
          <Mark />
          {brand.product.name}
        </Link>
        <Link className="link" href="/">
          Start a meeting
        </Link>
      </header>
      <section className="lead">
        <div className="intro">
          <p className="eyebrow">
            <span className="dot" aria-hidden="true" />
            {brand.agent.name}, the {brand.agent.label}
          </p>
          <h1>
            {brand.product.name} keeps <em>what your team decides.</em>
          </h1>
          <p className="sub">
            {brand.agent.name} listens to a meeting, writes down each decision, and brings it back when somebody goes
            against it. Scroll to follow one decision.
          </p>
        </div>
        <div className="actions">
          <p className="try">Try it in your next meeting</p>
          <p className="where">At the table, in Google Meet, or from a recording.</p>
          <Link className="btn y" href="/">
            Start a meeting
          </Link>
          <a className="btn" href="#story">
            Follow one decision
          </a>
        </div>
      </section>
      <div className="story" id="story">
        <ol ref={story}>
          {SCENES.map((scene, index) => (
            <li
              key={scene.id}
              data-scene={scene.id}
              data-rest={scene.restAt}
              data-on={on && now?.scene === scene.id ? "" : undefined}
              style={{ "--track": `${scene.track}vh` } as CSSProperties}
            >
              <div className="words">
                <p className="count" aria-hidden="true">
                  {String(index + 1).padStart(2, "0")}
                  <span> / {String(SCENES.length).padStart(2, "0")}</span>
                </p>
                <h2>{scene.title}</h2>
                <p>{scene.words}</p>
                <ul className="said">
                  {describe(restOf(scene).shot).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
                {on && restOf(scene).shot.view === "start" && (
                  <Link className="link" href="/">
                    Start a meeting
                  </Link>
                )}
              </div>
              {!on && <Picture shot={restOf(scene).shot} still />}
            </li>
          ))}
        </ol>
        {on && now && (
          <div className="pin">
            <Moves step={step}>
              <Picture shot={now.shot} still={false} said={said} />
              <div className="go-there">
                <Link
                  className={`btn y go${now.shot.view === "start" ? " shown" : ""}`}
                  href="/"
                  tabIndex={-1}
                  aria-hidden="true"
                >
                  Start a meeting
                </Link>
              </div>
            </Moves>
          </div>
        )}
      </div>
      <Parts />
      <p className="made-up">The people and the meetings on this page are made up.</p>
    </main>
  );
}
