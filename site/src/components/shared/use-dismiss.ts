import { type RefObject, useEffect } from "react";

/** A panel that's open closes with Escape, or with a press anywhere else. */
export function useDismiss(inside: RefObject<HTMLElement | null>, onClose: () => void) {
  useEffect(() => {
    const press = (event: PointerEvent) => {
      if (event.target instanceof Node && !inside.current?.contains(event.target)) onClose();
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("pointerdown", press);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", press);
      document.removeEventListener("keydown", key);
    };
  }, [inside, onClose]);
}
