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
  const ends = [0, 1].map(() => ({ hears: /** @type {Function[]} */ ([]), closed: /** @type {Function[]} */ ([]), knows: false }));
  let open = true;
  return ends.map((own, at) => ({
    onMessage: { addListener: (/** @type {Function} */ take) => own.hears.push(take) },
    onDisconnect: { addListener: (/** @type {Function} */ take) => own.closed.push(take) },
    postMessage(/** @type {unknown} */ message) {
      if (own.knows) throw new Error("Attempting to use a disconnected port object");
      const copy = JSON.stringify(message);
      setTimeout(() => { if (open) for (const take of ends[1 - at].hears) take(JSON.parse(copy)); }, 10);
    },
    disconnect() {
      if (!open) return;
      open = false;
      own.knows = true;
      setTimeout(() => { ends[1 - at].knows = true; for (const take of ends[1 - at].closed) take(); }, 10);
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
  /** The call that the program wants, as `hand.py` passes it on. @type {{ request: string, call: string } | null} */
  call = null;
  /** The call whose meeting has ended, as `hand.py` passes it on. @type {string | null} */
  leave = null;
  /** How one gets into the call in the next page. */
  entry = "free";
  /** Google leads whoever isn't signed in to another website. */
  leadsAway = false;
  /** Every address that the add-on has opened. @type {string[]} */
  opened = [];
  /** The pages that are open now, by their tab. @type {Map<number, any>} */
  tabs = new Map();
  #lastTab = 0;
  /** @type {any} */
  #program = null;
  /** @type {Function[]} */
  #onConnect = [];
  /** @type {Function[]} */
  #onInstalled = [];
  /** @type {Function[]} */
  #onMessage = [];
  /** @type {Function[]} */
  #onUpdated = [];

  constructor() {
    const runtime = {
      id: "made-up-add-on",
      getManifest: () => manifest,
      onMessage: { addListener: (/** @type {Function} */ take) => this.#onMessage.push(take) },
      onInstalled: { addListener: (/** @type {Function} */ take) => this.#onInstalled.push(take) },
      onStartup: { addListener: () => undefined },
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
        setTimeout(() => { if (this.#program === program) this.#say(); }, 50);
        return worker;
      },
    };
    const tabs = {
      query: async (/** @type {any} */ { url }) => {
        assert.deepEqual([...url], manifest.host_permissions);
        return [...this.tabs].flatMap(([id, window]) => (window ? [{ id }] : []));
      },
      create: async (/** @type {any} */ { url }) => {
        this.opened.push(url);
        const id = this.#load(++this.#lastTab, url);
        return { id };
      },
      update: async (/** @type {number} */ id, /** @type {any} */ { url }) => {
        if (!this.tabs.has(id)) throw new Error(`No tab with id: ${id}.`);
        this.opened.push(url);
        this.#close(id);
        this.#load(id, url);
      },
      remove: async (/** @type {number} */ id) => {
        if (!this.tabs.has(id)) throw new Error(`No tab with id: ${id}.`);
        this.#close(id);
      },
      onUpdated: { addListener: (/** @type {Function} */ take) => this.#onUpdated.push(take) },
    };
    const scripting = {
      executeScript: async (/** @type {any} */ { target, files }) => this.#bring(this.tabs.get(target.tabId), files),
    };
    vm.runInNewContext(file(`../addon/${manifest.background.service_worker}`), { chrome: { runtime, tabs, scripting }, setTimeout });
  }

  #say() {
    this.#program?.postMessage({ up: this.up, call: this.call, ...(this.leave ? { leave: this.leave } : {}) });
  }

  /** The meeting in this call has ended, or the program takes that back. @param {string | null} call */
  ended(call) {
    this.leave = call;
    this.#say();
  }

  /** The program wants the browser in this call, or in none. @param {{ request: string, call: string } | null} call */
  want(call) {
    this.call = call;
    this.#say();
  }

  /** @param {number} id @param {string} url */
  #load(id, url) {
    this.tabs.set(id, null);
    if (!this.leadsAway) this.#show(id, url);
    const tab = this.leadsAway ? {} : { url };
    setTimeout(() => { for (const take of this.#onUpdated) take(id, { status: "complete" }, tab); }, 100);
    return id;
  }

  /** @param {number} id */
  #close(id) {
    for (const port of this.tabs.get(id)?.ports ?? []) port.disconnect();
    this.tabs.delete(id);
  }

  /** The page that the add-on opened last. */
  get meet() {
    return this.tabs.get(this.#lastTab)?.meet;
  }

  /** The program's hand goes up or down. @param {boolean} up */
  hand(up) {
    this.up = up;
    this.#say();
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
    return this.#show(++this.#lastTab, HERE, beforeTheAddOn).meet;
  }

  /** @param {number} id @param {string} url */
  #show(id, url, beforeTheAddOn = false) {
    const virtualConsole = new VirtualConsole();
    const beforeParse = (/** @type {any} */ window) => {
      window.entry = this.entry;
      // A browser gives what's shown. This one gives everything, and the scripts of the page with it.
      Object.defineProperty(window.HTMLElement.prototype, "innerText", {
        get() { return [...this.querySelectorAll("div, button")].map((one) => one.textContent).join("\n"); },
      });
    };
    const dom = new JSDOM(file("meet.html"), { virtualConsole, runScripts: "dangerously", url, beforeParse });
    const window = /** @type {any} */ (dom.window);
    window.ports = [];
    const ifOpen = (/** @type {Function} */ run) => () => { if (this.tabs.get(id) === window) run(); };
    // Node's own clock, so that the test can move it.
    Object.assign(window, {
      setTimeout: (/** @type {Function} */ run, /** @type {number} */ ms) => setTimeout(ifOpen(run), ms),
      setInterval: (/** @type {Function} */ run, /** @type {number} */ ms) => setInterval(ifOpen(run), ms),
      chrome: {
        runtime: {
          connect: () => {
            const [page, worker] = ports();
            window.ports.push(page);
            for (const take of this.#onConnect) take(Object.assign(worker, { sender: { tab: { id } } }));
            return page;
          },
          sendMessage: async (/** @type {unknown} */ message) => {
            this.send(message, { id: "made-up-add-on", url: window.location.href });
          },
        },
      },
    });
    this.tabs.set(id, window);
    if (!beforeTheAddOn) this.#bring(window, manifest.content_scripts[0].js);
    return window;
  }
}

/** In small steps, because a timer that's set during a step begins at its end. @param {number} seconds */
function pass(seconds) {
  for (let left = seconds * 1000; left > 0; left -= 50) mock.timers.tick(50);
}

const RIGHT = { button: true, works: true };
const HERE = "https://meet.google.com/abc-defg-hij";
const ELSEWHERE = "https://meet.google.com/klm-nopq-rst";
const FRONT = "https://meet.google.com/";
const ONE = { request: "one", call: HERE };

/** What the program was told last about the hand. */
function hand() {
  const { button, works } = browser.told;
  return { button, works };
}

/** The promises between the timers. */
async function rest() {
  for (let turn = 0; turn < 20; turn += 1) await Promise.resolve();
}

/** @param {number} seconds */
async function wait(seconds) {
  for (let left = seconds * 1000; left > 0; left -= 50) {
    mock.timers.tick(50);
    await rest();
  }
}

/** @param {string | null} state @param {string | null} joined */
function told(state, joined = null, request = "one") {
  assert.deepEqual(browser.told.call, { joined, request, state });
}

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
  assert.deepEqual(hand(), RIGHT);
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
  assert.deepEqual(hand(), { button: false, works: true });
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
  assert.deepEqual(hand(), RIGHT);
});

test("it says that it can't find the button, and that it's there again", () => {
  const meet = inACall();
  meet.rename();
  pass(5);
  assert.deepEqual(hand(), { button: false, works: true });
  browser.hand(true);
  is(meet, false, 0);
  meet.join();
  is(meet, true, 1);
  assert.deepEqual(hand(), RIGHT);
});

test("a press that changes nothing is tried twice, and then it says so", () => {
  const meet = inACall();
  meet.deaf = true;
  browser.hand(true);
  is(meet, false, 2);
  assert.deepEqual(hand(), { button: true, works: false });
  meet.deaf = false;
  meet.personPresses();
  is(meet, true, 2);
  assert.deepEqual(hand(), RIGHT);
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
  assert.deepEqual(hand(), RIGHT); // the hand is as it was
});

test("it opens the call that the program wants, and joins it with one press", async () => {
  await wait(5);
  assert.deepEqual(browser.opened, [], "nothing is opened before");
  browser.want(ONE);
  await wait(0.2);
  told("opening");
  await wait(5);
  told("in_call", HERE);
  assert.deepEqual([browser.meet.joined, browser.meet.joinPresses], [true, 1]);
  browser.want(null);
  await wait(5);
  assert.equal(browser.meet.joined, true, "it stays in the call when the meeting is on");
  assert.deepEqual(browser.opened, [HERE]);
  told(null, HERE, /** @type {any} */ (null));
});

test("it asks to be let in, and waits for as long as it takes", async () => {
  browser.entry = "ask";
  browser.want(ONE);
  await wait(3);
  told("asking");
  await wait(120);
  told("asking");
  assert.equal(browser.meet.joinPresses, 1);
  browser.meet.join();
  await wait(1);
  told("in_call", HERE);
});

for (const [what, happens, state] of /** @type {[string, string, string][]} */ ([
  ["the host says no", "deny", "refused"],
  ["nobody answers", "nobody", "not_let_in"],
])) {
  test(`it says so when ${what}, and asks again only if the program wants it again`, async () => {
    browser.entry = "ask";
    browser.want(ONE);
    await wait(3);
    browser.meet[happens]();
    await wait(1);
    told(state);
    browser.want(null);
    await wait(30);
    assert.deepEqual(browser.opened, [HERE, FRONT]);
    assert.equal(browser.meet.joinPresses, 0);
    browser.want({ request: "two", call: HERE });
    await wait(3);
    told("asking", null, "two");
    assert.equal(browser.tabs.size, 1);
  });
}

for (const [entry, state] of [["wrong", "wrong_link"], ["guest", "signed_out"], ["new", "opening"]]) {
  test(`a page for "${entry}" is ${state}, and nothing is pressed there`, async () => {
    browser.entry = entry;
    browser.want(ONE);
    await wait(30);
    told(state);
    assert.equal(browser.meet.joinPresses, 0);
  });
}

test("somebody who isn't signed in is led away from Meet", async () => {
  browser.leadsAway = true;
  browser.want(ONE);
  await wait(3);
  told("signed_out");
  browser.want(null);
  await wait(3);
  assert.deepEqual(browser.opened, [HERE], "the page to sign in stays open for a person");
});

test("it doesn't go on asking when nobody waits for it any more", async () => {
  browser.entry = "ask";
  browser.want(ONE);
  await wait(3);
  browser.want(null);
  await wait(1);
  assert.deepEqual(browser.opened, [HERE, FRONT]);
  assert.equal(browser.meet.before, "door");
});

test("a button that does nothing is pressed twice and no more", async () => {
  browser.entry = "deaf";
  browser.want(ONE);
  await wait(60);
  assert.equal(browser.meet.joinPresses, 2);
  told("opening");
});

test("a call that the browser is in already isn't opened again", async () => {
  const meet = browser.open();
  meet.join();
  await wait(2);
  browser.want(ONE);
  await wait(2);
  told("in_call", HERE);
  assert.deepEqual([browser.opened, meet.joined], [[], true]);
});

test("another call takes the place of the one before", async () => {
  browser.open().join();
  await wait(2);
  browser.want({ request: "two", call: ELSEWHERE });
  await wait(5);
  told("in_call", ELSEWHERE, "two");
  assert.deepEqual([browser.opened, browser.tabs.size], [[ELSEWHERE], 1]);
});

test("a page that somebody opened by hand isn't joined", async () => {
  const meet = browser.open();
  await wait(10);
  assert.deepEqual([meet.joined, meet.joinPresses], [false, 0]);
});

test("the program is started again on the way, and the browser goes on", async () => {
  browser.entry = "ask";
  browser.want(ONE);
  await wait(3);
  browser.stopProgram();
  await wait(5);
  assert.equal(browser.starts, 2);
  told("asking");
  assert.deepEqual(browser.opened, [HERE]);
});

test("nothing but a call's link is ever opened", async () => {
  for (const call of [
    "http://meet.google.com/abc-defg-hij",
    "https://meet.google.com/abc-defg-hij?authuser=1",
    "https://meet.google.com/landing",
    "https://meet.google.com.example.com/abc-defg-hij",
    "https://example.com/",
    "javascript:alert(1)",
  ]) {
    browser.want({ request: call, call });
    await wait(2);
  }
  assert.deepEqual(browser.opened, []);
});

/** In the call that the program wanted, and the meeting is on. */
async function inTheMeeting() {
  browser.want(ONE);
  await wait(5);
  told("in_call", HERE);
  browser.want(null);
  await wait(1);
  return browser.meet;
}

test("it leaves the call when its meeting has ended, and only its own tab goes", async () => {
  const meet = await inTheMeeting();
  browser.ended(HERE);
  await wait(1);
  assert.deepEqual(browser.opened, [HERE, FRONT]);
  assert.equal(browser.tabs.size, 1, "the last tab stays open");
  assert.equal(browser.meet.joined, false);
  assert.equal(meet.joined, true, "Meet's own button isn't pressed: the tab goes to Meet's first page");
  assert.equal(meet.pressedForOthers, false);
  told(null, null, /** @type {any} */ (null));
});

test("it leaves once for each time it's told, so somebody can join again by hand", async () => {
  await inTheMeeting();
  browser.ended(HERE);
  await wait(1);
  browser.meet.join();
  browser.hand(true);
  await wait(3);
  assert.equal(browser.meet.joined, true);
  assert.deepEqual(browser.opened, [HERE, FRONT]);
});

test("a call that it's wanted in again isn't left", async () => {
  await inTheMeeting();
  browser.want({ request: "two", call: HERE });
  browser.ended(HERE);
  await wait(3);
  assert.equal(browser.meet.joined, true);
  assert.deepEqual(browser.opened, [HERE]);
});

test("another call, or a link that isn't a call, is never left", async () => {
  await inTheMeeting();
  for (const call of [ELSEWHERE, "https://example.com/abc-defg-hij", `${HERE}?authuser=1`]) {
    browser.ended(call);
    await wait(1);
  }
  assert.equal(browser.meet.joined, true);
  assert.deepEqual(browser.opened, [HERE]);
});
