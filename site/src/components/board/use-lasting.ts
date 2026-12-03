import { useEffect, useState } from "react";

/** How long something has to be wrong before it's said. */
const WRONG_MS = 3_000;

/** The note once it has been true for a while. It goes at once. */
export function useLasting(note: string | null): string | null {
  const [lasting, setLasting] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setLasting(note), note === null ? 0 : WRONG_MS);
    return () => clearTimeout(timer);
  }, [note]);
  return note === null ? null : lasting;
}
