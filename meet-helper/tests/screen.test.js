// The pictures of a shared screen, in a page like a Meet call with three people and one shared screen. The canvas is
// made up, and draws each video as its shade, so the test sees exactly which video went into a picture.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, mock, test } from "node:test";
import { JSDOM, VirtualConsole } from "jsdom";

/** @param {string} name */
const file = (name) => readFileSync(new URL(name, import.meta.url), "utf8");

/** A call, with the add-on's scripts for the screen in it. */
function openCall() {
  const dom = new JSDOM(file("screen.html"), {
    virtualConsole: new VirtualConsole(),
    runScripts: "dangerously",
    url: "https://meet.google.com/abc-defg-hij",
  });
  const { window } = dom;
  /** @type {any[]} */
  const said = [];
  /** @type {Element[]} */
  const drawn = [];
  let shade = 0;
  const context = {
    drawImage(/** @type {any} */ video) {
      drawn.push(video);
      shade = Number(video.dataset.shade);
    },
    getImageData: (/** @type {number} */ _x, /** @type {number} */ _y, /** @type {number} */ w, /** @type {number} */ h) => ({
      data: new Uint8ClampedArray(w * h * 4).fill(shade),
    }),
  };
  Object.assign(window.HTMLCanvasElement.prototype, {
    getContext: () => context,
    toBlob(/** @type {Function} */ done, /** @type {string} */ type) {
      done(new Blob([`made-up ${type} of shade ${shade}`], { type }));
    },
  });
  Object.assign(window, {
    setTimeout,
    setInterval,
    Date,
    Blob,
    chrome: { runtime: { sendMessage: async (/** @type {any} */ message) => { said.push(JSON.parse(JSON.stringify(message))); } } },
  });
  for (const name of ["screen.js", "shots.js"]) {
    const script = window.document.createElement("script");
    script.textContent = file(`../addon/${name}`);
    window.document.head.append(script);
  }
  return { window, call: window.call, said, drawn };
}

/** In small steps, with time for what each look awaits. @param {number} seconds */
async function pass(seconds) {
  for (let left = seconds * 1000; left > 0; left -= 100) {
    mock.timers.tick(100);
    for (let turn = 0; turn < 20; turn++) await Promise.resolve();
  }
}

/** @param {string} type @param {number} shade */
const pictureOf = (type, shade) => ({ screen: btoa(`made-up ${type} of shade ${shade}`), type });

beforeEach(() => mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"] }));
afterEach(() => mock.timers.reset());

test("only the shared screen is found, not a face, nor the list of people or the chat", () => {
  const { window, call } = openCall();
  assert.equal(window.sharedVideo(), call.screen);
});

test("it finds none when it isn't sure", () => {
  const { window, call } = openCall();
  call.screen.dataset.width = "0"; // not playing yet
  assert.equal(window.sharedVideo(), null);
  call.screen.dataset.width = "2057";

  const second = call.presentation.cloneNode(true);
  call.size(second.querySelector("video"));
  call.presentation.after(second); // two screens that both look shared
  assert.equal(window.sharedVideo(), null);
  second.remove();

  const camera = window.document.querySelector("video");
  call.screen.parentElement.append(camera); // a face in the same tile
  assert.equal(window.sharedVideo(), null);
});

test("a person's tile isn't a screen, even with a second video that shows nothing", () => {
  const { window, call } = openCall();
  call.stopSharing();
  assert.equal(window.sharedVideo(), null);
  for (const tile of window.document.querySelectorAll("[data-participant-id]")) {
    tile.append(window.document.createTextNode(" Zoom in")); // one of the buttons is not enough
  }
  assert.equal(window.sharedVideo(), null);
});

test("without the buttons it's no screen", () => {
  const { window, call } = openCall();
  for (const button of call.presentation.querySelectorAll("button")) button.remove();
  assert.equal(window.sharedVideo(), null);
});

test("a picture when the sharing starts and when the screen changes, at most one in 2 seconds", async () => {
  const { call, said, drawn } = openCall();
  await pass(2);
  assert.deepEqual(said, [pictureOf("image/webp", 200)]);
  assert.ok(drawn.length > 0 && drawn.every((video) => video === call.screen));

  await pass(4);
  assert.equal(said.length, 1); // the same screen

  call.screen.dataset.shade = "90";
  call.screen.dataset.shade = "60";
  await pass(1);
  assert.equal(said.length, 1);
  await pass(1);
  assert.deepEqual(said.at(-1), pictureOf("image/webp", 60));
  assert.equal(said.length, 2);
  assert.ok(drawn.every((video) => video === call.screen));
});

test("it says the same screen is still there, and once that it's gone", async () => {
  const { call, said } = openCall();
  await pass(2);
  await pass(10);
  assert.deepEqual(said.slice(1), [{ sharing: true }]);
  call.stopSharing();
  await pass(6);
  assert.deepEqual(said.slice(2), [{ sharing: false }]);
  call.startSharing();
  await pass(2);
  assert.deepEqual(said.at(-1), pictureOf("image/webp", 200));
});

test("JPEG where the browser can't write WebP", async () => {
  const { window, said } = openCall();
  const write = window.HTMLCanvasElement.prototype.toBlob;
  window.HTMLCanvasElement.prototype.toBlob = function (/** @type {BlobCallback} */ done, /** @type {string} */ type) {
    if (type === "image/webp") done(new Blob(["png"], { type: "image/png" }));
    else write.call(this, done, type);
  };
  await pass(2);
  assert.deepEqual(said, [pictureOf("image/jpeg", 200)]);
});

test("a clear change counts, a moving pointer doesn't", () => {
  const { window } = openCall();
  const before = new Uint8ClampedArray(160 * 90).fill(100);
  const pointer = before.slice();
  pointer.fill(255, 500, 520);
  assert.equal(window.changedClearly(before, pointer), false);
  const text = before.slice();
  text.fill(0, 2000, 2100);
  assert.equal(window.changedClearly(before, text), true);
  assert.equal(window.changedClearly(null, before), true);
  assert.equal(window.changedClearly(before, before.slice()), false);
});
