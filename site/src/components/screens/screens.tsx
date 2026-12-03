"use client";

// Pictures of the screen somebody shared in a Google Meet call, on the cards that came of what was said then. The
// program saves them and says which cards they belong to. Here they're shown small on their card, and large over the
// page after a click.

import type { CardId, MeetingId, Screen } from "@buildberry/contracts";
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Icon } from "@/components/shared/icon";
import type { Live, ScreenCame } from "@/lib/live";
import { calm, run } from "@/lib/motion";
import { useSaved } from "@/lib/use-live";

/** One thing going to a new place, from `design/look/ux.md`. */
const CARRY = "cubic-bezier(.32, .72, 0, 1)";
const CARRY_MS = 520;
const ARRIVE_MS = 280;

export const showsScreens = (live: Live) => live.features.includes("screens");

/**
 * A meeting's pictures, by the cards they belong to: what was saved, with what came since. `live` is the page's own
 * line to the program, also on a page that shows an earlier meeting, so a picture deleted elsewhere goes there too.
 * `again` reads the saved ones once more.
 */
export function useScreens(live: Live, meeting: MeetingId | null, again: unknown = null): Record<CardId, Screen> {
  const on = showsScreens(live) && meeting !== null;
  const path = on ? `/api/meetings/${encodeURIComponent(meeting)}/screens` : null;
  const { value } = useSaved<Screen[]>(path, `${live.connected} ${again}`);
  return useMemo(() => (on ? byCard(value ?? [], live.screens, meeting) : {}), [on, value, live.screens, meeting]);
}

/** Each card's picture. One that came later takes the place of what was saved, and one with no cards is gone. */
export function byCard(saved: Screen[], came: ScreenCame[], meeting: MeetingId | null): Record<CardId, Screen> {
  const all = new Map(saved.map((one) => [one.id, one]));
  for (const { screen, meeting: from } of came) {
    if (all.has(screen.id) || from === meeting) all.set(screen.id, screen);
  }
  const cards: Record<CardId, Screen> = {};
  for (const screen of all.values()) for (const card of screen.cards) cards[card] ??= screen;
  return cards;
}

export const pictureOf = (screen: Screen) => `/api/screens/${encodeURIComponent(screen.id)}`;

interface Props {
  screen: Screen;
  /** What the card says. The large view has it as its name. */
  name: string;
  big?: boolean;
}

/** A small picture that opens large. It keeps its space while it loads, and takes none if it can't be loaded. */
export function ScreenPicture({ screen, name, big = false }: Props) {
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    run(
      button.current,
      [
        { opacity: 0, transform: "translateY(12px)" },
        { opacity: 1, transform: "none" },
      ],
      ARRIVE_MS,
    );
  }, []);
  const close = useCallback(() => {
    setOpen(false);
    button.current?.focus();
  }, []);
  if (failed) return null;
  return (
    <>
      <button
        ref={button}
        className={big ? "screen-picture big" : "screen-picture"}
        type="button"
        aria-haspopup="dialog"
        aria-label={`See the shared screen: ${name}`}
        title="See the shared screen"
        style={{ aspectRatio: `${screen.width} / ${screen.height}` }}
        onClick={() => setOpen(true)}
      >
        {/* biome-ignore lint/performance/noImgElement: the program serves the picture as it was saved, and the site is a static build with no image server. */}
        <img
          src={pictureOf(screen)}
          alt=""
          width={screen.width}
          height={screen.height}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
        />
      </button>
      {open && <LargeView screen={screen} name={name} from={button.current} onClose={close} />}
    </>
  );
}

interface LargeProps {
  screen: Screen;
  name: string;
  from: HTMLElement | null;
  onClose: () => void;
}

/** The picture over the page, grown out of the small one. Escape, a click beside it, or Close takes it away. */
function LargeView({ screen, name, from, onClose }: LargeProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  // While the dialog is open as a modal, the rest of the page can't take the focus, so it's closed before the small
  // picture gets the focus back.
  const shut = () => {
    const view = dialog.current;
    if (view && typeof view.close === "function") view.close();
    else view?.removeAttribute("open");
    onClose();
  };
  useLayoutEffect(() => {
    const view = dialog.current;
    if (!view) return;
    if (typeof view.showModal === "function") view.showModal();
    else view.setAttribute("open", "");
    view.querySelector<HTMLButtonElement>(".close")?.focus();
    grow(view.querySelector("img"), from);
  }, [from]);
  return (
    <dialog
      ref={dialog}
      className="screen-view"
      aria-label={name}
      onCancel={(event) => {
        event.preventDefault();
        shut();
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        shut();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget || event.target instanceof HTMLDivElement) shut();
      }}
    >
      <div className="screen-frame">
        {/* biome-ignore lint/performance/noImgElement: the program serves the picture as it was saved, and the site is a static build with no image server. */}
        <img
          src={pictureOf(screen)}
          alt={`The shared screen when this was said: ${name}`}
          width={screen.width}
          height={screen.height}
        />
      </div>
      <button className="close tool" type="button" onClick={shut}>
        <Icon name="x" />
        Close
      </button>
    </dialog>
  );
}

/** From where the small picture is to where the large one is, in one carry. */
function grow(picture: HTMLElement | null, from: HTMLElement | null) {
  if (!picture || !from) return;
  const to = picture.getBoundingClientRect();
  const was = from.getBoundingClientRect();
  if (calm() || !to.width || !was.width) {
    run(picture, [], 150);
    return;
  }
  const scale = was.width / to.width;
  const frames = [
    { transformOrigin: "0 0", transform: `translate(${was.left - to.left}px, ${was.top - to.top}px) scale(${scale})` },
    { transformOrigin: "0 0", transform: "none" },
  ];
  run(picture, frames, CARRY_MS, CARRY);
}
