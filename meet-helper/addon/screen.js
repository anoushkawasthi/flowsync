// Everything the add-on knows about how Google Meet shows a shared screen. When Meet changes, this is the file to change.
//
// Each person, and each shared screen, is a tile marked `data-participant-id`. A person's tile has their name in it. A
// shared screen's tile has no name, but it has buttons that a person's tile doesn't: "Zoom in", "Open in new window" and
// "Enter Full Screen". So that's how it's known, as seen in a real call on 3 December 2026. The words are in the
// language of the Google account, and only English is known here.
//
// A tile can hold a second video that shows nothing, so only videos with a picture count. It only says which video is
// the shared screen when exactly one video is certainly that. Anything less certain, and it says none: no picture is
// better than a picture of somebody's face.

const SCREEN_BUTTONS = [/\bzoom in\b/i, /\b(open in new window|enter full ?screen)\b/i];
const TILE = "[data-participant-id]";

/** @param {Element} tile */
function tileWords(tile) {
  const labels = [tile, ...tile.querySelectorAll("[aria-label]")].map((one) => one.getAttribute("aria-label") ?? "");
  return [tile instanceof HTMLElement ? tile.innerText ?? tile.textContent : tile.textContent, ...labels].join(" ");
}

/** @param {Element} video */
function showsSomething(video) {
  return video instanceof HTMLVideoElement && video.videoWidth > 0 && video.videoHeight > 0;
}

/** Whether a tile is a shared screen's: it has the buttons, and one video with a picture. @param {Element} tile */
function isScreenTile(tile) {
  const words = tileWords(tile);
  const showing = [...tile.querySelectorAll("video")].filter(showsSomething);
  return showing.length === 1 && SCREEN_BUTTONS.every((button) => button.test(words));
}

/** The video of the shared screen, if exactly one is certainly that. */
function sharedVideo() {
  const found = new Set();
  for (const video of document.querySelectorAll("video")) {
    if (!showsSomething(video)) continue;
    const tile = video.closest(TILE);
    if (tile && tile.querySelector(TILE) === null && isScreenTile(tile)) found.add(video);
  }
  return found.size === 1 ? /** @type {HTMLVideoElement} */ ([...found][0]) : null;
}
