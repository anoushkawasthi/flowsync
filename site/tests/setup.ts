// What a browser has and jsdom doesn't. Moves are over at once.
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

if (typeof window !== "undefined") {
  window.matchMedia = (media) =>
    ({ media, matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
  Element.prototype.animate = () => ({ finished: Promise.resolve(), finish() {} }) as unknown as Animation;
}

afterEach(cleanup);
