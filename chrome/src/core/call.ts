// Finds the call in a Google Meet address. Nothing here needs a browser.

const MEET = "meet.google.com";
const CODE = /^[a-z]{3}-[a-z]{4}-[a-z]{3}$/;

/**
 * The call's link, ending after its code, such as `https://meet.google.com/abc-defg-hij`,
 * or null when the address isn't a call or the room before it.
 * The account number (`/u/1/`, `?authuser=1`) and everything after a `?` or `#` are left out.
 */
export function callLink(address: string): string | null {
  let url: URL;
  try {
    url = new URL(address);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.hostname !== MEET) return null;
  const parts = url.pathname.split("/").filter(Boolean);
  let i = 0;
  for (;;) {
    if (parts[i] === "_meet") i += 1;
    else if (parts[i] === "u" && /^\d+$/.test(parts[i + 1] ?? "")) i += 2;
    else break;
  }
  if (parts.length !== i + 1) return null;
  const code = (parts[i] as string).toLowerCase();
  return CODE.test(code) ? `https://${MEET}/${code}` : null;
}

/** Whether a page of Meet gets the button: only a call, or the room before it. */
export function hasButton(address: string): boolean {
  return callLink(address) !== null;
}
