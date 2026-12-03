// Runs in Google Meet's page, and takes a picture of the shared screen when it has clearly changed. `screen.js` finds
// the screen's video, and only that video is ever drawn, so nobody's face, name or chat is in a picture.
//
// It looks every 2 seconds, so there's at most one picture in that time. The worker hands it on to `hand.py`, which
// posts it to the program. When the screen stays the same, it says so every 10 seconds, and when there's no shared
// screen any more, it says that once.

const SHOT_LOOK_MS = 2000;
const SHOT_STILL_MS = 10000;
const SHOT_WIDEST = 1600;
const SHOT_BIGGEST = 1_900_000;
/** The small grey copy that two looks are compared on. */
const THUMB_WIDTH = 160;
const THUMB_HEIGHT = 90;
/** How much one small pixel has to change to count, out of 255. */
const THUMB_STEP = 24;
/** How many of them have to change for the screen to have changed clearly. A moving pointer is fewer. */
const THUMB_SHARE = 0.003;

/** @type {Uint8ClampedArray | null} The small copy of the last picture that was sent. */
let shotThumb = null;
let shotSharing = false;
let shotSaidAt = 0;
let shotBusy = false;

/**
 * Whether the screen has changed clearly between two small copies.
 * @param {ArrayLike<number> | null} before
 * @param {ArrayLike<number>} now
 */
function changedClearly(before, now) {
  if (!before || before.length !== now.length) return true;
  let changed = 0;
  for (let at = 0; at < now.length; at++) if (Math.abs(now[at] - before[at]) > THUMB_STEP) changed++;
  return changed >= Math.max(1, now.length * THUMB_SHARE);
}

/** The video, drawn small and grey, or null if it can't be drawn. @param {HTMLVideoElement} video */
function thumbOf(video) {
  const canvas = document.createElement("canvas");
  canvas.width = THUMB_WIDTH;
  canvas.height = THUMB_HEIGHT;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  context.drawImage(video, 0, 0, THUMB_WIDTH, THUMB_HEIGHT);
  const { data } = context.getImageData(0, 0, THUMB_WIDTH, THUMB_HEIGHT);
  const grey = new Uint8ClampedArray(THUMB_WIDTH * THUMB_HEIGHT);
  for (let at = 0; at < grey.length; at++) grey[at] = (data[at * 4] * 3 + data[at * 4 + 1] * 6 + data[at * 4 + 2]) / 10;
  return grey;
}

/** The whole video as WebP, or JPEG where WebP can't be written, at most 1600 pixels wide. @param {HTMLVideoElement} video */
async function pictureOf(video) {
  const width = Math.min(video.videoWidth, SHOT_WIDEST);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = Math.round((video.videoHeight * width) / video.videoWidth);
  canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
  for (const quality of [0.8, 0.6]) {
    for (const type of ["image/webp", "image/jpeg"]) {
      const blob = await new Promise((done) => canvas.toBlob(done, type, quality));
      if (blob instanceof Blob && blob.type === type && blob.size <= SHOT_BIGGEST) {
        const bytes = new Uint8Array(await blob.arrayBuffer());
        let text = "";
        for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
        return { screen: btoa(text), type };
      }
    }
  }
  return null;
}

/** @param {object} message */
function sayAboutScreen(message) {
  chrome.runtime.sendMessage(message).catch(() => undefined);
}

async function lookAtScreen() {
  const video = sharedVideo();
  if (!video) {
    if (shotSharing) sayAboutScreen({ sharing: false });
    shotSharing = false;
    shotThumb = null;
    return;
  }
  const thumb = thumbOf(video);
  if (!thumb) return;
  if (!shotSharing || changedClearly(shotThumb, thumb)) {
    const picture = await pictureOf(video);
    if (!picture) return;
    shotThumb = thumb;
    shotSharing = true;
    shotSaidAt = Date.now();
    sayAboutScreen(picture);
  } else if (Date.now() - shotSaidAt >= SHOT_STILL_MS) {
    shotSaidAt = Date.now();
    sayAboutScreen({ sharing: true });
  }
}

setInterval(() => {
  if (shotBusy) return;
  shotBusy = true;
  // A picture that fails never disturbs the meeting, nor the hand.
  lookAtScreen()
    .catch(() => undefined)
    .finally(() => { shotBusy = false; });
}, SHOT_LOOK_MS);
