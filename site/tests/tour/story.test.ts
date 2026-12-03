import { expect, test } from "vitest";
import { SCENES, STEPS, stepAt, whereIs } from "@/components/tour/story";

const tracks = [
  { top: 1000, height: 1000 },
  { top: 2000, height: 500 },
  { top: 2500, height: 2000 },
];

test("the reading line finds its scene and how far into it", () => {
  expect(whereIs(tracks, 400)).toEqual({ scene: 0, within: 0 });
  expect(whereIs(tracks, 1999)).toEqual({ scene: 0, within: 0.999 });
  expect(whereIs(tracks, 2000)).toEqual({ scene: 1, within: 0 });
  expect(whereIs(tracks, 2125)).toEqual({ scene: 1, within: 0.25 });
  expect(whereIs(tracks, 9000)).toEqual({ scene: 2, within: 1 });
});

const ORDER = {
  talk: ["talk"],
  decision: ["board", "heard"],
  settled: ["final", "idea", "rest", "job"],
  hand: ["week-2", "week-3", "redis", "hand", "speaking"],
  "pull-request": ["change", "comment"],
  start: ["comment", "start"],
};

test("scrolling down a scene shows its steps in order, and scrolling up shows them in reverse", () => {
  const down = (scene: number) => {
    const seen: string[] = [];
    for (let at = 0; at <= 100; at++) {
      const id = STEPS[stepAt(scene, at / 100)]?.id ?? "";
      if (seen.at(-1) !== id) seen.push(id);
    }
    return seen;
  };
  SCENES.forEach((scene, i) => {
    expect(down(i)).toEqual(ORDER[scene.id]);
    const up: string[] = [];
    for (let at = 100; at >= 0; at--) {
      const id = STEPS[stepAt(i, at / 100)]?.id ?? "";
      if (up.at(-1) !== id) up.push(id);
    }
    expect(up).toEqual([...ORDER[scene.id]].reverse());
  });
});

test("each scene rests on its own picture", () => {
  expect(SCENES.map((scene, i) => STEPS[stepAt(i, scene.restAt)]?.id)).toEqual([
    "talk",
    "heard",
    "job",
    "hand",
    "comment",
    "start",
  ]);
});

test("the agent speaks only after its hand was up", () => {
  const hand = STEPS.findIndex((step) => step.id === "hand");
  expect(STEPS[hand]?.shot.agent).toBe("hand");
  expect(STEPS.slice(0, hand + 1).some((step) => step.shot.agent === "speaking")).toBe(false);
  expect(STEPS[hand + 1]?.shot.agent).toBe("speaking");
});
