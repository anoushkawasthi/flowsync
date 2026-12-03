// The add-on's own files, in a page like Meet's, with a made-up Chrome between its parts. `agent/tests/live/test_meet_hand.py`
// has the same page in the real Chrome.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, mock, test } from "node:test";
import vm from "node:vm";
import { JSDOM, VirtualConsole } from "jsdom";

/** @param {string} name */
const file = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
const manifest = JSON.parse(file("../addon/manifest.json"));

/** Both ends of a connection, as `chrome.runtime` gives them. What one end says reaches the other a moment later. */
function ports() {
  const ends = [0, 1].map(() => ({ hears: /** @type {Function[]} */ ([]), closed: /** @type {Function[]} */ ([]) }));
  let open = true;
  return ends.map((own, at) => ({
    onMessage: { addListener: (/** @type {Function} */ take) => own.hears.push(take) },
    onDisconnect: { addListener: (/** @type {Function} */ take) => own.closed.push(take) },
    postMessage(/** @type {unknown} */ message) {
      if (!open) throw new Error("Attempting to use a disconnected port object");
      const copy = JSON.stringify(message);
      setTimeout(() => { if (open) for (const take of ends[1 - at].hears) take(JSON.parse(copy)); }, 10);
    },
    disconnect() {
      if (!open) return;
      open = false;
      setTimeout(() => { for (const take of ends[1 - at].closed) take(); }, 10);
    },
  }));
}

/** Chrome with the add-on, and the program at the other end of it. */
class Browser {
  /** What the program was told last about the hand, or null while it doesn't run. @type {any} */
  told = null;
  /** What the program was told about a shared screen. @type {any[]} */
  screens = [];
  starts = 0;
  up = false;
  /** @type {any} */
  #program = null;
  /** @type {Function[]} */
  #onConnect = [];
  /** @type {Function[]} */
  #onInstalled = [];
  /** @type {Function[]} */
  #onMessage = [];
  /** @type {any[]} */
  #windows = [];

  constructor() {
    const runtime = {
      id: "made-up-add-on",
      getManifest: () => manifest,
      onMessage: { addListener: (/** @type {Function} */ take) => this.#onMessage.push(take) },
      onInstalled: { addListener: (/** @type {Function} */ take) => this.#onInstalled.push(take) },
      onConnect: { addListener: (/** @type {Function} */ take) => this.#onConnect.push(take) },
      connectNative: (/** @type {string} */ name) => {
        assert.equal(name, "meeting_room.hand");
        const [worker, program] = ports();
        this.starts += 1;
        this.#program = program;
        program.onMessage.addListener((/** @type {any} */ now) => {
          if ("screen" in now || "sharing" in now) this.screens.push(now);
          else this.told = now;
        });
        program.onDisconnect.addListener(() => { this.#program = this.told = null; });
        setTimeout(() => { if (this.#program === program) program.postMessage({ up: this.up }); }, 50);
        return worker;
      },
    };
    const tabs = {
      query: async (/** @type {any} */ { url }) => {
        assert.deepEqual([...url], manifest.host_permissions);
        return this.#windows.map((_, at) => ({ id: at + 1 }));
      },
    };
    const scripting = {
      executeScript: async (/** @type {any} */ { target, files }) => this.#bring(this.#windows[target.tabId - 1], files),
    };
    vm.runInNewContext(file(`../addon/${manifest.background.service_worker}`), { chrome: { runtime, tabs, scripting } });
  }

  /** The program's hand goes up or down. @param {boolean} up */
  hand(up) {
    this.up = up;
    this.#program?.postMessage({ up });
  }

  /** A one-off message to the worker, as `chrome.runtime.sendMessage` sends it. @param {unknown} message @param {object} sender */
  send(message, sender) {
    for (const take of this.#onMessage) take(JSON.parse(JSON.stringify(message)), sender);
  }

  stopProgram() {
    const program = this.#program;
    this.#program = this.told = null;
    program.disconnect();
  }

  async install() {
    for (const take of this.#onInstalled) await take();
  }

  /** As scripts of the page's own, so a name that's taken stops the second one. @param {any} window @param {string[]} names */
  #bring(window, names) {
    for (const name of names) {
      const script = window.document.createElement("script");
      script.textContent = file(`../addon/${name}`);
      window.document.head.append(script);
    }
  }

  open({ beforeTheAddOn = false } = {}) {
    const virtualConsole = new VirtualConsole();
    const dom = new JSDOM(file("meet.html"), { virtualConsole, runScripts: "dangerously", url: "https://meet.google.com/abc-defg-hij" });
    const { window } = dom;
    // Node's own clock, so that the test can move it.
    Object.assign(window, {
      setTimeout,
      setInterval,
      chrome: {
        runtime: {
          connect: () => {
            const [page, worker] = ports();
            for (const take of this.#onConnect) take(worker);
            return page;
          },
          sendMessage: async (/** @type {unknown} */ message) => {
            this.send(message, { id: "made-up-add-on", url: window.location.href });
          },
        },
      },
    });
    this.#windows.push(window);
    if (!beforeTheAddOn) this.#bring(window, manifest.content_scripts[0].js);
    return window.meet;
  }
}

/** In small steps, because a timer that's set during a step begins at its end. @param {number} seconds */
function pass(seconds) {
  for (let left = seconds * 1000; left > 0; left -= 50) mock.timers.tick(50);
}

const RIGHT = { button: true, works: true };

/** @type {Browser} */
let browser;
beforeEach(() => {
  mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
  browser = new Browser();
});
afterEach(() => mock.timers.reset());

function inACall() {
  const meet = browser.open();
  meet.join();
  pass(2);
  assert.deepEqual(browser.told, RIGHT);
  return meet;
}

/** @param {any} meet @param {boolean} up @param {number} presses */
function is(meet, up, presses) {
  pass(30);
  assert.deepEqual({ up: meet.up, presses: meet.presses }, { up, presses });
  assert.equal(meet.pressedForOthers, false);
}

test("it may only run on Meet's pages and talk to the program beside Chrome", () => {
  // `scripting` is for pages that were open before the add-on, and goes no further than `host_permissions`.
  assert.deepEqual(manifest.permissions, ["nativeMessaging", "scripting"]);
  assert.deepEqual(manifest.host_permissions, ["https://meet.google.com/*"]);
  assert.deepEqual(manifest.content_scripts.map((/** @type {any} */ one) => one.matches), [["https://meet.google.com/*"]]);
  for (const more of ["optional_permissions", "optional_host_permissions", "externally_connectable"]) {
    assert.ok(!(more in manifest), more);
  }
});

test("the hand goes up and down with the program's hand", () => {
  const meet = inACall();
  is(meet, false, 0);
  browser.hand(true);
  is(meet, true, 1);
  browser.hand(false);
  is(meet, false, 2);
});

test("it isn't pressed when a person has already done it", () => {
  const meet = inACall();
  meet.personPresses();
  pass(1);
  browser.hand(true);
  is(meet, true, 0);
  meet.personPresses();
  is(meet, false, 0); // the program's hand is still up, and the person has the last word
  browser.hand(false);
  is(meet, false, 0);
});

test("a hand that went up before the call was joined is shown in it", () => {
  const meet = browser.open();
  browser.hand(true);
  pass(20);
  assert.deepEqual(browser.told, { button: false, works: true });
  meet.join();
  is(meet, true, 1);
});

test("it's shown again after leaving and joining, and after the page was loaded again", () => {
  const meet = inACall();
  browser.hand(true);
  is(meet, true, 1);
  meet.leave();
  pass(10);
  meet.join();
  is(meet, true, 2);
  is(inACall(), true, 1);
});

test("the program is started again, and the hand is as it says then", () => {
  const meet = inACall();
  browser.hand(true);
  is(meet, true, 1);
  browser.stopProgram();
  is(meet, true, 1);
  assert.equal(browser.starts, 2);
  browser.up = false;
  browser.stopProgram();
  is(meet, false, 2);
  assert.deepEqual(browser.told, RIGHT);
});

test("it says that it can't find the button, and that it's there again", () => {
  const meet = inACall();
  meet.rename();
  pass(5);
  assert.deepEqual(browser.told, { button: false, works: true });
  browser.hand(true);
  is(meet, false, 0);
  meet.join();
  is(meet, true, 1);
  assert.deepEqual(browser.told, RIGHT);
});

test("a press that changes nothing is tried twice, and then it says so", () => {
  const meet = inACall();
  meet.deaf = true;
  browser.hand(true);
  is(meet, false, 2);
  assert.deepEqual(browser.told, { button: true, works: false });
  meet.deaf = false;
  meet.personPresses();
  is(meet, true, 2);
  assert.deepEqual(browser.told, RIGHT);
});

test("a page that was open before the add-on gets it, and the others don't get it twice", async () => {
  const early = browser.open({ beforeTheAddOn: true });
  early.join();
  await browser.install();
  browser.hand(true);
  pass(3);
  assert.deepEqual([early.up, early.presses], [true, 1]);
  await browser.install();
  early.personPresses();
  pass(10);
  assert.deepEqual([early.up, early.presses], [false, 1]);
});

test("pictures of a shared screen go to the program from Meet's pages, and nothing else does", () => {
  inACall();
  const fromMeet = { id: "made-up-add-on", url: "https://meet.google.com/abc-defg-hij" };
  const picture = { screen: "UklGRg==", type: "image/webp" };
  browser.send(picture, fromMeet);
  browser.send({ sharing: true }, fromMeet);
  browser.send({ sharing: false }, fromMeet);
  browser.send(picture, { id: "another-add-on", url: fromMeet.url });
  browser.send(picture, { id: "made-up-add-on", url: "https://evil.example/" });
  browser.send({ up: true }, fromMeet);
  browser.send("text", fromMeet);
  pass(1);
  assert.deepEqual(browser.screens, [picture, { sharing: true }, { sharing: false }]);
  assert.deepEqual(browser.told, RIGHT); // the hand is as it was
});
