// Everything the add-on knows about Google Meet's page. When Meet changes, this is the file to change.
//
// The button for the hand is in the bar at the bottom. Its label says what a press would do, with the shortcut behind it:
// "Raise hand (ctrl + alt + h)" while the hand is down, and "Lower hand (ctrl + alt + h)" while it's up. The label is in
// the language of the Google account, and only English is known here.

const RAISE_OR_LOWER = /^(raise|lower) hand(\s*\(.*\))?$/i;
/** In the list of people, "Lower hand" is for somebody else. */
const FOR_OTHERS = "[role=list], [role=listitem]";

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
