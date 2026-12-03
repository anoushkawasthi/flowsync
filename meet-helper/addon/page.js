// Runs in Google Meet's page. It keeps Meet's hand as the program's hand is, and joins the call that the program wants
// this page in. `meet.js` finds the buttons.
//
// It presses the hand when the program's hand has changed, or when the call has just appeared, and only if Meet's hand
// isn't already right. In between, people can press the button too, and it leaves that alone.

const LOOK_MS = 500;
const GONE_LOOKS = 6;
/** How many looks Meet gets to show that a press worked. */
const PRESS_LOOKS = 10;
const MOST_PRESSES = 2;

/**
 * @typedef {{ request: string, call: string }} Wish
 * @typedef {{ button: boolean, works: boolean, joined: string | null, request: string | null, state: string | null }} Now
 */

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

/** @type {Wish | null} The call that this page is here for. */
let wish = null;
/** @type {string | null} */
let state = null;
let joinPresses = 0;
let joinWaiting = 0;

function lookAgain() {
  done = false;
  presses = 0;
  waiting = 0;
}

/** @param {{ up: boolean | null, call: Wish | null }} message */
function hear({ up, call }) {
  if (call?.request !== wish?.request) {
    wish = call;
    state = null;
    joinPresses = 0;
    joinWaiting = 0;
  }
  if (up !== null && up !== wanted) {
    wanted = up;
    lookAgain();
  }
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
  const joined = joinedCall();
  if (wish) state = goIn(wish, joined);
  tell({
    button: missed < GONE_LOOKS,
    works: done || presses < MOST_PRESSES || waiting > 0,
    joined,
    request: wish?.request ?? null,
    state,
  });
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

/**
 * One look on the way into the call: how far it is now.
 * @param {Wish} wish
 * @param {string | null} joined
 */
function goIn(wish, joined) {
  if (joined === wish.call) return "in_call";
  const out = keptOut();
  if (out) return out;
  // Meet can take a moment after the press, and says nothing then.
  if (joinWaiting > 0) {
    joinWaiting -= 1;
  } else if (joinPresses < MOST_PRESSES && location.origin + location.pathname === wish.call) {
    const button = joinButton();
    if (button) {
      joinPresses += 1;
      joinWaiting = PRESS_LOOKS;
      button.click();
    }
  }
  return state === "asking" ? state : "opening";
}

/** @param {Now} now */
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
