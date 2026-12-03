// Turns text from decision files into plain text that is safe to show.

// Control characters and the ones that change the direction of text.
// biome-ignore lint/suspicious/noControlCharactersInRegex: these are the characters being removed
const HIDDEN = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f‎‏‪-‮⁦-⁩]/g;

/** Text on one line, for a label in the list. */
export function oneLine(text: string): string {
  return text.replace(HIDDEN, "").replace(/\s+/g, " ").trim();
}

/** Text that may have several lines. */
export function plain(text: string): string {
  return text.replace(/\r\n?/g, "\n").replace(/\t/g, "  ").replace(HIDDEN, "").trim();
}
