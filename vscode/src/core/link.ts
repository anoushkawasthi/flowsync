// Builds the link to a decision's page on the board's site.
import { isDecisionId } from "./decisions";

/**
 * `<address>/decision?id=<id>`, or null when the address isn't a plain web address.
 * The link can only go to the address in the setting: its own query and fragment are dropped.
 */
export function decisionLink(address: string, id: string): string | null {
  if (!isDecisionId(id)) return null;
  let base: URL;
  try {
    base = new URL(address.trim());
  } catch {
    return null;
  }
  if (base.protocol !== "https:" && base.protocol !== "http:") return null;
  if (base.username !== "" || base.password !== "" || base.hostname === "") return null;
  const path = base.pathname.replace(/\/+$/, "");
  const link = new URL(`${base.origin}${path}/decision`);
  link.searchParams.set("id", id);
  if (link.origin !== base.origin || !link.pathname.startsWith(`${path}/`)) return null;
  return link.toString();
}
