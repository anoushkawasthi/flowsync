import { useEffect, useRef } from "react";
import { chime } from "@/lib/chime";
import type { Live } from "@/lib/live";
import { useSound } from "@/lib/use-sound";

/** In the room, a raised hand makes one short sound, on the page that has the microphone. */
export function useChime(live: Live) {
  const { sound } = useSound();
  const hand = live.hand?.id ?? null;
  const before = useRef(hand);
  const here = live.meeting?.mode === "table" && sound.state !== "closed";
  useEffect(() => {
    if (hand !== null && hand !== before.current && here) void chime();
    before.current = hand;
  }, [hand, here]);
}
