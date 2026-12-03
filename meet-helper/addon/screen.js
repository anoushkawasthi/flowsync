// Everything the add-on knows about how Google Meet shows a shared screen. When Meet changes, this is the file to change.
//
// Each person, and each shared screen, is a tile with one video in it. A shared screen's tile has the sharer's name
// with "(Presentation)" or "(Presenting)" behind it, or says "… is presenting". The words are in the language of the
// Google account, and only English is known here.
//
// It only says which video is the shared screen when exactly one video is certainly that. Anything less certain, and
// it says none: no picture is better than a picture of somebody's face.

const PRESENTATION = /\((presentation|presenting)\)|\bis presenting\b/i;
/** Where Meet marks a tile. Without one, the nearest parent that has no other video counts as the tile. */
const TILE = "[data-participant-id], [data-requested-participant-id]";
const TILE_LEVELS = 6;

/** @param {Element} tile */
function tileWords(tile) {
  const labels = [tile, ...tile.querySelectorAll("[aria-label]")].map((one) => one.getAttribute("aria-label") ?? "");
  return [tile.textContent ?? "", ...labels].join(" ");
}

/** The tile a video is in, or null if that can't be told. @param {HTMLVideoElement} video */
function tileOf(video) {
  const marked = video.closest(TILE);
  if (marked) return marked.querySelectorAll("video").length === 1 ? marked : null;
  let tile = null;
  let here = video.parentElement;
  for (let level = 0; here && here !== document.body && level < TILE_LEVELS; level++, here = here.parentElement) {
    if (here.querySelectorAll("video").length !== 1) break;
    tile = here;
  }
  return tile;
}

/** The video of the shared screen, if exactly one is certainly that. */
function sharedVideo() {
  const found = [];
  for (const video of document.querySelectorAll("video")) {
    if (!(video instanceof HTMLVideoElement) || !video.videoWidth || !video.videoHeight) continue;
    const tile = tileOf(video);
    if (tile && PRESENTATION.test(tileWords(tile))) found.push(video);
  }
  return found.length === 1 ? found[0] : null;
}
