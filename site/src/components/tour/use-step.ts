import { type RefObject, useEffect, useState } from "react";
import { STEPS, saidAt, stepAt, type Track, whereIs } from "./story";

export interface Place {
  step: number;
  said: number;
}

const WORD = 0.02;

export function useStep(story: RefObject<HTMLOListElement | null>, on: boolean): Place {
  const [place, setPlace] = useState<Place>({ step: 0, said: 0 });
  useEffect(() => {
    if (!on) return;
    let tracks: Track[] = [];
    let frame = 0;
    const measure = () => {
      const scenes = story.current ? [...story.current.querySelectorAll<HTMLElement>(":scope > [data-scene]")] : [];
      tracks = scenes.map((scene) => {
        const box = scene.getBoundingClientRect();
        return { top: box.top + window.scrollY, height: box.height };
      });
    };
    const read = () => {
      frame = 0;
      const { scene, within } = whereIs(tracks, window.scrollY + window.innerHeight / 2);
      const step = stepAt(scene, within);
      const said = Math.round(saidAt(STEPS[step] ?? STEPS[0], scene, within) / WORD) * WORD;
      setPlace((old) => (old.step === step && old.said === said ? old : { step, said }));
    };
    const ask = () => {
      if (!frame) frame = requestAnimationFrame(read);
    };
    const resize = () => {
      measure();
      ask();
    };
    measure();
    read();
    window.addEventListener("scroll", ask, { passive: true });
    window.addEventListener("resize", resize);
    document.fonts?.ready.then(resize);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", ask);
      window.removeEventListener("resize", resize);
    };
  }, [story, on]);
  return place;
}
