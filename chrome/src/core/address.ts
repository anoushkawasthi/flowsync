// Checks the site's address, and makes the address of the page in the panel.
import { brand } from "@buildberry/contracts";

export type Checked = { ok: true; address: string } | { ok: false; problem: string };

const LOCAL = new Set(["localhost", "127.0.0.1", "[::1]"]);

/** The site's address as it's kept: https, or http for this computer, with no `/` at the end. */
export function checkAddress(text: string): Checked {
  const typed = text.trim();
  if (typed === "") return { ok: false, problem: `Type the address of ${brand.site.name}.` };
  let url: URL;
  try {
    url = new URL(typed);
  } catch {
    return { ok: false, problem: "That isn't a web address. It starts with https://" };
  }
  const local = LOCAL.has(url.hostname) || url.hostname.endsWith(".localhost");
  if (url.protocol === "http:" && !local) {
    return { ok: false, problem: "Use https. Only an address on this computer, such as localhost, can use http." };
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") {
    return { ok: false, problem: "Use an address that starts with https://" };
  }
  if (url.username !== "" || url.password !== "") {
    return { ok: false, problem: "Leave the name and password out of the address." };
  }
  return { ok: true, address: `${url.origin}${url.pathname.replace(/\/+$/, "")}` };
}

/** The page in the panel: `<address>/meet?call=<the call's link>`. */
export function frameAddress(address: string, call: string, page = "meet"): string {
  const url = new URL(`${address}/${page}`);
  url.searchParams.set("call", call);
  return url.toString();
}
