// Everything the add-on knows about Google Meet's page. When Meet changes, this is the file to change.
//
// The button for the hand is in the bar at the bottom. Its label says what a press would do, with the shortcut behind it:
// "Raise hand (ctrl + alt + h)" while the hand is down, and "Lower hand (ctrl + alt + h)" while it's up.
//
// Before the call, a link leads to a page with "Join now", or with "Ask to join" if somebody in the call has to say yes.
// The labels are in the language of the Google account, and only English is known here.

const RAISE_OR_LOWER = /^(raise|lower) hand(\s*\(.*\))?$/i;
/** In the list of people, "Lower hand" is for somebody else. */
const FOR_OTHERS = "[role=list], [role=listitem]";
const BUTTONS = "button, [role=button]";
const JOIN = /^(join now|ask to join)$/i;
const LEAVE = /^leave call(\s*\(.*\))?$/i;
/** Only somebody who isn't signed in is asked for a name. */
const NAME = "input[aria-label='Your name' i], input[placeholder='Your name' i]";

/** What the page says while it keeps somebody out. The first one that fits counts. @type {[RegExp, string][]} */
const SAYS = [
  [/no one (responded|answered)/i, "not_let_in"],
  [/denied your request|request to join was denied|you can.t join this (video )?call|you.ve been removed/i, "refused"],
  [/check your meeting code|invalid video call name|(code|link) has expired/i, "wrong_link"],
  [/asking to (be let in|join)|when someone lets you in|until a meeting host (brings|lets) you/i, "asking"],
];

/** The button for one's own hand, and whether that hand is up now. Null if it isn't on the page. */
function handButton() {
  const found = [];
  for (const element of document.querySelectorAll("button[aria-label], [role=button][aria-label]")) {
    const label = RAISE_OR_LOWER.exec(element.getAttribute("aria-label")?.trim() ?? "");
    if (label && element instanceof HTMLElement && !element.closest(FOR_OTHERS)) {
      found.push({ element, up: label[1].toLowerCase() === "lower", shortcut: Boolean(label[2]) });
    }
  }
  return found.find((one) => one.shortcut) ?? found[0] ?? null;
}

/** The link of the call that this page is in, or null. */
function joinedCall() {
  const inIt = [...document.querySelectorAll("button[aria-label], [role=button][aria-label]")].some((button) =>
    LEAVE.test(button.getAttribute("aria-label")?.trim() ?? ""),
  );
  return inIt ? location.origin + location.pathname : null;
}

/** The button that joins the call, if it can be pressed. */
function joinButton() {
  for (const button of document.querySelectorAll(BUTTONS)) {
    const off = button.matches(":disabled, [aria-disabled=true]");
    // Around the words there can be more elements, and next to them an icon, whose name is text too.
    const words = [button.getAttribute("aria-label"), ...[button, ...button.querySelectorAll("*")].map(ownText)];
    if (!off && button instanceof HTMLElement && words.some((text) => JOIN.test(text?.trim() ?? ""))) return button;
  }
  return null;
}

/** @param {Element} element */
function ownText(element) {
  return [...element.childNodes].map((node) => (node.nodeType === Node.TEXT_NODE ? node.textContent : "")).join("");
}

/** What keeps the browser out of the call, as the page says it. Null if it says nothing of the kind. */
function keptOut() {
  if (document.querySelector(NAME)) return "signed_out";
  const text = document.body?.innerText ?? "";
  return SAYS.find(([words]) => words.test(text))?.[1] ?? null;
}
