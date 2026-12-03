import { useEffect } from "react";

/** Keep the screen on. A page that goes out of sight loses this, so it's asked for again when it's back. */
export function useAwake(on: boolean) {
  useEffect(() => {
    if (!on || !("wakeLock" in navigator)) return;
    let held: WakeLockSentinel | null = null;
    let wanted = true;
    const hold = () => {
      if (document.visibilityState !== "visible") return;
      navigator.wakeLock.request("screen").then(
        (lock) => {
          if (wanted) held = lock;
          else void lock.release();
        },
        () => undefined, // a laptop that saves power may say no, and then the screen does what it always does
      );
    };
    hold();
    document.addEventListener("visibilitychange", hold);
    return () => {
      wanted = false;
      document.removeEventListener("visibilitychange", hold);
      void held?.release();
    };
  }, [on]);
}
