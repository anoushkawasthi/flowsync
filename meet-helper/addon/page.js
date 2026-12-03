// Runs in Google Meet's page, and keeps its hand as the program's hand is. `meet.js` finds the button.
//
// It presses when the program's hand has changed, or when the call has just appeared, and only if Meet's hand isn't
// already right. In between, people can press the button too, and it leaves that alone.

const LOOK_MS = 500;
const GONE_LOOKS = 6;
/** How many looks Meet gets to show that a press worked. */
const PRESS_LOOKS = 10;
const MOST_PRESSES = 2;

/** @type {chrome.runtime.Port | null} */
let worker = null;
/** @type {boolean | null} How the program's hand is, or null before it has said so. */
let wanted = null;
/** Meet's hand has been as wanted, since that last changed. */
let done = false;
let presses = 0;
let waiting = 0;
let missed = GONE_LOOKS;
let told = "";

function lookAgain() {
  done = false;
  presses = 0;
  waiting = 0;
}

/** @param {{ up: boolean }} message */
function hear({ up }) {
  if (up === wanted) return;
  wanted = up;
  lookAgain();
  look();
}

function look() {
  const button = handButton();
  if (button) {
    missed = 0;
    if (wanted !== null && !done) turn(button, wanted);
  } else if (++missed === GONE_LOOKS) {
    lookAgain();
  }
  tell({ button: missed < GONE_LOOKS, works: done || presses < MOST_PRESSES || waiting > 0 });
}

/**
 * @param {{ element: HTMLElement, up: boolean }} button
 * @param {boolean} up
 */
function turn(button, up) {
  if (button.up === up) {
    done = true;
  } else if (waiting > 0) {
    waiting -= 1;
  } else if (presses < MOST_PRESSES) {
    presses += 1;
    waiting = PRESS_LOOKS;
    button.element.click();
  }
}

/** @param {{ button: boolean, works: boolean }} now */
function tell(now) {
  const text = JSON.stringify(now);
  if (!worker || text === told) return;
  told = text;
  worker.postMessage(now);
}

function connect() {
  worker = chrome.runtime.connect();
  told = "";
  worker.onMessage.addListener(hear);
  worker.onDisconnect.addListener(() => {
    worker = null;
    setTimeout(connect, 1000);
  });
}

connect();
setInterval(look, LOOK_MS);
