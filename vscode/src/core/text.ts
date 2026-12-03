// Turns text from decision files into plain text that is safe to show.
import { type SharedDecision, statusWords } from "./decisions";

/** Control characters, and the ones that change the direction of text. */
function hidden(code: number): boolean {
  return (
    code <= 0x08 ||
    (code >= 0x0b && code <= 0x1f) ||
    (code >= 0x7f && code <= 0x9f) ||
    code === 0x200e ||
    code === 0x200f ||
    (code >= 0x202a && code <= 0x202e) ||
    (code >= 0x2066 && code <= 0x2069)
  );
}

function strip(text: string): string {
  return Array.from(text)
    .filter((c) => !hidden(c.codePointAt(0) ?? 0))
    .join("");
}

/** Text on one line, for a label in the list. */
export function oneLine(text: string): string {
  return strip(text.replace(/\s+/g, " ")).trim();
}

/** Text that may have several lines. */
export function plain(text: string): string {
  const lines = text.replace(/\r\n?/g, "\n").replace(/\t/g, "  ");
  return strip(lines).trim();
}

/** A decision as plain text, to read inside the editor. */
export function decisionText(decision: SharedDecision, all: readonly SharedDecision[]): string {
  const name = (id: string) => {
    const other = all.find((d) => d.id === id);
    return other ? `${oneLine(other.title)} (${id})` : id;
  };
  const block = (heading: string, lines: string[]) =>
    lines.length === 0 ? [] : ["", heading, ...lines.map((line) => `  ${line.replace(/\n/g, "\n  ")}`)];
  const listed = (label: string, ids: readonly string[]) =>
    ids.length === 0 ? [] : [`${label}: ${ids.map(name).join(", ")}`];

  const lines = [
    oneLine(decision.title),
    `Status: ${statusWords(decision.status)}`,
    `Decided: ${decision.decided_at.slice(0, 10)}`,
    ...block("Chosen", [plain(decision.choice)]),
    ...block("Why", [plain(decision.why) || "No reason was given."]),
    ...block(
      "Also considered",
      decision.rejected.map((r) => (plain(r.why) ? `${oneLine(r.option)}: ${plain(r.why)}` : oneLine(r.option))),
    ),
    ...block("Covers", [
      ...(decision.covers.files.length ? [`Files: ${decision.covers.files.map(oneLine).join(", ")}`] : []),
      ...(decision.covers.areas.length ? [`Areas: ${decision.covers.areas.map(oneLine).join(", ")}`] : []),
    ]),
    ...block(
      "Holds while",
      decision.conditions.map((c) => plain(c.text)),
    ),
    ...block("Linked decisions", [
      ...(decision.replaced_by ? [`Replaced by: ${name(decision.replaced_by)}`] : []),
      ...listed("Replaces", decision.replaces),
      ...listed("Depends on", decision.depends_on),
      ...listed("Goes against", decision.conflicts_with),
    ]),
  ];
  return `${lines.join("\n")}\n`;
}
