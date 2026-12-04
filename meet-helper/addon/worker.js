// Carries messages between Meet's pages and the program beside this Chrome: about the hand, and pictures of a shared
// screen. It also opens the call that the program wants, and leaves a call whose meeting has ended. Chrome starts that program, and only this add-on may talk to
// it. Neither it nor the pages are connected to anything else.

const PROGRAM = "meeting_room.hand";
const AGAIN_MS = 1000;
const FRONT = "https://meet.google.com/";
/** The only addresses that are ever opened. `contracts/call.py` has the same. */
const A_CALL = /^https:\/\/meet\.google\.com\/[a-z]{3}-[a-z]{4}-[a-z]{3}$/;

/** @type {Map<chrome.runtime.Port, Now>} What each page last said. */
const pages = new Map();
/** @type {chrome.runtime.Port | null} */
let program = null;
/** @type {boolean | null} */
let up = null;

/** @type {Wish | null} The call that the program wants this browser in. */
let wanting = null;
/** @type {string | null} How far that is. */
let way = null;
/** @type {number | undefined} The tab that was opened for it. */
let tab;
/** @type {string | null} The call that the program said last to leave, because its meeting has ended there. */
let left = null;

/** The hand is shown if one of the pages has the button. */
function report() {
  const all = [...pages.values()];
  program?.postMessage({
    button: all.some((one) => one.button),
    works: all.every((one) => one.works),
    call: { joined: all.find((one) => one.joined)?.joined ?? null, request: wanting?.request ?? null, state: way },
  });
}

/** Only the page that was opened for the call may join it. @param {chrome.runtime.Port} page */
function tell(page) {
  page.postMessage({ up, call: page.sender?.tab?.id === tab ? wanting : null });
}

function start() {
  const started = chrome.runtime.connectNative(PROGRAM);
  program = started;
  started.onMessage.addListener((message) => {
    up = message.up;
    if (message.call?.request === wanting?.request) {
      for (const page of pages.keys()) tell(page);
    } else {
      want(message.call);
    }
    leave(message.leave ?? null);
  });
  started.onDisconnect.addListener(() => {
    if (program !== started) return;
    program = null;
    setTimeout(start, AGAIN_MS);
  });
  report();
}

/** The program wants something else. @param {Wish | null} next */
async function want(next) {
  const [last, lastWay] = [wanting, way];
  wanting = next && A_CALL.test(next.call) ? next : null;
  way = wanting && "opening";
  if (wanting) {
    await openCall(wanting);
  } else if (last && tab && lastWay !== "in_call" && lastWay !== "signed_out") {
    // Nobody waits for it any more, so it doesn't go on asking.
    await chrome.tabs.update(tab, { url: FRONT }).catch(() => undefined);
  }
  for (const page of pages.keys()) tell(page);
  report();
}

/**
 * The meeting in this call has ended, so the agent's own tab leaves it for Meet's first page. Nothing is closed, and the
 * call goes on for everybody else. It's done once for each time the program says so, and never in a call it wants.
 * @param {string | null} call
 */
async function leave(call) {
  if (call === left) return;
  left = call;
  if (!call || !A_CALL.test(call) || wanting?.call === call) return;
  const there = [...pages].filter(([, page]) => page.joined === call).map(([page]) => page.sender?.tab?.id);
  for (const id of new Set(there)) if (id) await chrome.tabs.update(id, { url: FRONT }).catch(() => undefined);
}

/** @param {Wish} now */
async function openCall(now) {
  const there = [...pages].find(([, page]) => page.joined === now.call)?.[0].sender?.tab?.id;
  if (there) {
    tab = there;
    return;
  }
  // The call gets a new tab, and the others close: the agent can be in one call only.
  const old = (await chrome.tabs.query({ url: chrome.runtime.getManifest().host_permissions })).map(({ id }) => id);
  if (tab) old.push(tab);
  if (wanting !== now) return;
  tab = (await chrome.tabs.create({ url: now.call })).id;
  for (const id of new Set(old)) if (id) await chrome.tabs.remove(id).catch(() => undefined);
}

chrome.runtime.onConnect.addListener((page) => {
  pages.set(page, { button: false, works: true, joined: null, request: null, state: null });
  tell(page);
  report();
  page.onMessage.addListener((/** @type {Now} */ now) => {
    pages.set(page, now);
    if (wanting && now.request === wanting.request && now.state) way = now.state;
    report();
  });
  page.onDisconnect.addListener(() => {
    pages.delete(page);
    report();
  });
});

// A picture of the shared screen, or word that it's the same or gone, from `shots.js`. It goes to the program, which runs
// from Chrome's start on, also with no page of Meet open. While the program is being started again, it's dropped.
chrome.runtime.onMessage.addListener((message, sender) => {
  const fromMeet = sender.id === chrome.runtime.id && sender.url?.startsWith("https://meet.google.com/");
  const aboutScreen = typeof message?.screen === "string" || typeof message?.sharing === "boolean";
  if (fromMeet && aboutScreen) program?.postMessage(message);
});

// Google leads somebody who isn't signed in away from Meet. Chrome tells the add-on no address there, because it may see
// only Meet's.
chrome.tabs.onUpdated.addListener((id, change, { url }) => {
  if (!wanting || id !== tab || change.status !== "complete" || url?.startsWith(FRONT)) return;
  way = "signed_out";
  report();
});

// Chrome starts this file only when there's something for it to hear. It has to run from Chrome's start on.
chrome.runtime.onStartup.addListener(() => undefined);

// Chrome only brings the scripts into pages that open later. At the room's start, Meet can be open before the add-on is
// there. A page that has them already refuses them, because their names are taken.
chrome.runtime.onInstalled.addListener(async () => {
  for (const { matches, js = [] } of chrome.runtime.getManifest().content_scripts ?? []) {
    for (const { id } of await chrome.tabs.query({ url: matches })) {
      // It may have been closed by now.
      if (id) await chrome.scripting.executeScript({ target: { tabId: id }, files: js }).catch(() => undefined);
    }
  }
});

start();
