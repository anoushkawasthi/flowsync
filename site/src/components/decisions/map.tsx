import type { DecisionId } from "@buildberry/contracts";
import { type CSSProperties, useEffect, useLayoutEffect, useRef } from "react";
import { Words } from "@/components/shared/title";
import { idOf } from "./decisions";
import { FONT, type Line, type Plan, UNIT, WORDS } from "./plan";

/** A size in the drawing's own units. */
const u = (size: number) => `calc(var(--u) * ${Math.round(size * 10) / 10})`;

/** With more thin lines than this, the ones of the decision that's picked stand out from the others. */
const MANY = 8;

interface Props {
  plan: Plan;
  picked: DecisionId | null;
  found: (id: DecisionId) => boolean;
  onPick: (id: DecisionId) => void;
  /** Told how many units fit across, when that changes. */
  onRoom: (units: number) => void;
}

export function DecisionsMap({ plan, picked, found, onPick, onRoom }: Props) {
  const scroll = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const box = scroll.current;
    if (!box || typeof ResizeObserver === "undefined") return;
    const tell = () => {
      const { paddingLeft, paddingRight } = getComputedStyle(box);
      const across = box.clientWidth - Number.parseFloat(paddingLeft) - Number.parseFloat(paddingRight);
      const unit = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) * UNIT;
      // Whole tens, so a small change in the window doesn't draw it again.
      if (across > 0 && unit > 0) onRoom(Math.floor(across / unit / 10) * 10);
    };
    const watch = new ResizeObserver(tell);
    watch.observe(box);
    return () => watch.disconnect();
  }, [onRoom]);

  // A map that's larger than its place opens at the decision that's picked, with what led to it on its left. When
  // another one is picked from the column beside it, the map goes there.
  const shown = useRef(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: it's for the decision that's picked now.
  useLayoutEffect(() => {
    const [box, node] = [scroll.current, scroll.current?.querySelector<HTMLElement>(".node.picked")];
    if (!box || !node) return;
    const areas = box.querySelector<HTMLElement>(".areas")?.offsetWidth ?? 0;
    const heads = box.querySelector<HTMLElement>(".heads")?.offsetHeight ?? 0;
    const seen =
      node.offsetLeft >= box.scrollLeft + areas &&
      node.offsetLeft + node.offsetWidth <= box.scrollLeft + box.clientWidth &&
      node.offsetTop >= box.scrollTop + heads &&
      node.offsetTop + node.offsetHeight <= box.scrollTop + box.clientHeight;
    if (!seen) {
      const least = node.offsetLeft + node.offsetWidth * 1.2 - box.clientWidth;
      // No decision is cut on the left, if that's possible.
      const startOf = (one: HTMLElement) => one.offsetLeft - areas - 8;
      const starts = [...box.querySelectorAll<HTMLElement>(".node")].map(startOf).filter((start) => start >= least);
      const left = starts.length > 0 ? Math.min(...starts) : startOf(node);
      const top = node.offsetTop - heads - (box.clientHeight - heads - node.offsetHeight) / 2;
      const smooth = shown.current && !matchMedia("(prefers-reduced-motion: reduce)").matches;
      box.scrollTo?.({ left, top, behavior: smooth ? "smooth" : "instant" });
    }
    shown.current = true;
  }, [picked]);

  // The lines of the one that's picked are over the others.
  const ofPicked = (line: Line) => line.ends.some((end) => end === picked);
  const lines = [...plan.lines].sort((a, b) => Number(ofPicked(a)) - Number(ofPicked(b)));
  const joins = plan.lines.filter((line) => line.kind === "join").length;
  const size = {
    "--u": `${UNIT}rem`,
    width: u(plan.width),
    height: u(plan.height),
    fontSize: u(FONT),
  } as CSSProperties;
  return (
    <>
      <div
        className="scroll"
        ref={scroll}
        onScroll={({ currentTarget: box }) => box.classList.toggle("moved", box.scrollLeft > 0)}
      >
        <div className={joins > MANY ? "plan many" : "plan"} style={size}>
          <svg viewBox={`0 0 ${plan.width} ${plan.height}`} aria-hidden="true">
            {plan.bands.slice(1).map((band) => (
              <path key={band.name} className="rule" d={`M0 ${band.rule}H${plan.width}`} />
            ))}
            {lines.map((line) => (
              <g key={line.id} className={ofPicked(line) ? "on" : undefined}>
                <path className={line.kind} data-line={line.id} pathLength={1} d={line.path} />
                {line.head && <path className={`${line.kind} head`} data-line={`${line.id} head`} d={line.head} />}
              </g>
            ))}
          </svg>
          <div className="heads" style={{ height: u(plan.head), marginBottom: u(-plan.head) }}>
            <i />
            {plan.meetings.map(({ id, x, width, date, name }) => (
              <p key={id} className="m" data-at={`meeting ${id}`} style={{ left: u(x + 9), width: u(width - 14) }}>
                {date}
                <small>{name}</small>
              </p>
            ))}
          </div>
          {plan.lines.map(
            ({ id, kind, label }) =>
              label &&
              kind !== "join" && (
                <p
                  key={id}
                  className={kind === "clash" ? "pill y" : "pill"}
                  data-of={id}
                  style={{ left: u(label.x), top: u(label.y) }}
                >
                  {WORDS[kind]}
                </p>
              ),
          )}
          {plan.nodes.map(({ record, column, x, y, width, height, gone }) => {
            const id = idOf(record);
            const on = id === picked;
            const look = `node${gone ? " gone" : ""}${on ? " picked" : ""}${found(id) ? "" : " dim"}`;
            return (
              <button
                key={id}
                type="button"
                className={look}
                data-at={id}
                data-column={column}
                aria-pressed={on}
                style={{ left: u(x), top: u(y), width: u(width), height: u(height) }}
                onClick={() => onPick(id)}
              >
                {on && <i className="bg" />}
                <span className={on ? "the-title" : undefined}>
                  <Words title={{ text: record.shared.title, out: [] }} />
                </span>
              </button>
            );
          })}
          <div className="areas">
            {plan.bands.map(({ name, y, rule }) => (
              <p
                key={name}
                className="b"
                data-at={`area ${name}`}
                style={{ top: u(rule), paddingTop: u(y - rule + 13) }}
              >
                {name}
              </p>
            ))}
          </div>
        </div>
      </div>
      {joins > 0 && <p className="key">A thin line joins a decision to the one it depends on.</p>}
    </>
  );
}
