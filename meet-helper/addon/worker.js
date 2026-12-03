// Carries messages between Meet's pages and the program beside this Chrome: about the hand, and pictures of a shared
// screen. Chrome starts that program, and only this add-on may talk to it. Neither it nor the pages are connected to
// anything else.

const PROGRAM = "meeting_room.hand";

/** @type {Map<chrome.runtime.Port, { button: boolean, works: boolean }>} What each page last said. */
const pages = new Map();
/** @type {chrome.runtime.Port | null} */
let program = null;
/** @type {{ up: boolean } | null} */
let hand = null;

/** The hand is shown if one of the pages has the button. */
function report() {
  const all = [...pages.values()];
  program?.postMessage({
    button: all.some((one) => one.button),
    works: all.every((one) => one.works),
  });
}

function start() {
  const started = chrome.runtime.connectNative(PROGRAM);
  program = started;
  started.onMessage.addListener((message) => {
    hand = message;
    for (const page of pages.keys()) page.postMessage(message);
  });
  started.onDisconnect.addListener(() => {
    if (program !== started) return;
    program = null;
    hand = null;
    // The pages connect again in a second, and that starts it again.
    for (const page of pages.keys()) page.disconnect();
    pages.clear();
  });
}

chrome.runtime.onConnect.addListener((page) => {
  pages.set(page, { button: false, works: true });
  if (!program) start();
  if (hand) page.postMessage(hand);
  report();
  page.onMessage.addListener((now) => {
    pages.set(page, now);
    report();
  });
  page.onDisconnect.addListener(() => {
    pages.delete(page);
    if (pages.size) {
      report();
    } else {
      program?.disconnect();
      program = null;
      hand = null;
    }
  });
});

// A picture of the shared screen, or word that it's the same or gone, from `shots.js`. It goes to the program only while a
// page is connected for the hand, which is always the case in a call.
chrome.runtime.onMessage.addListener((message, sender) => {
  const fromMeet = sender.id === chrome.runtime.id && sender.url?.startsWith("https://meet.google.com/");
  const aboutScreen = typeof message?.screen === "string" || typeof message?.sharing === "boolean";
  if (fromMeet && aboutScreen) program?.postMessage(message);
});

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
