import { useEffect, useState } from "react";

/** How long a question such as "End the meeting?" waits for the second press. */
const SURE_MS = 4_000;

export function useSure(): [boolean, (sure: boolean) => void] {
  const [sure, setSure] = useState(false);
  useEffect(() => {
    if (!sure) return;
    const timer = setTimeout(() => setSure(false), SURE_MS);
    return () => clearTimeout(timer);
  }, [sure]);
  return [sure, setSure];
}
