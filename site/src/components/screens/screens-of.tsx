"use client";

// The pictures of a decision's card, on the decision's page, in a place of their own below the slot.

import type { Card, DecisionRecord, MeetingId } from "@buildberry/contracts";
import type { Live } from "@/lib/live";
import { ScreenPicture, useScreens } from "./screens";

interface Props {
  record: DecisionRecord;
  meeting: MeetingId | null;
  /** The board of its meeting, to find the cards that stand for it. */
  cards: Card[];
  live: Live;
}

export function ScreensOf({ record, meeting, cards, live }: Props) {
  const screens = useScreens(live, meeting);
  const shown = [
    ...new Map(
      cards
        .filter((card) => card.record === record.shared.id && screens[card.id])
        .map((card) => [screens[card.id].id, screens[card.id]]),
    ).values(),
  ];
  if (shown.length === 0) return null;
  return (
    <section className="screens-of" aria-label="On the shared screen">
      <h2>On the shared screen</h2>
      {shown.map((screen) => (
        <ScreenPicture key={screen.id} screen={screen} name={record.shared.title} big />
      ))}
    </section>
  );
}
