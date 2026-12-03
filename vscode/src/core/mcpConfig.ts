// Adds the decision server to a project's `.mcp.json`, and never changes what's already there.

export interface ServerEntry {
  command: string;
  args: string[];
}

export type AddResult =
  | { kind: "added"; text: string }
  | { kind: "already" }
  | { kind: "taken" }
  | { kind: "broken"; reason: string };

/** What adding the server would do, given the file's text, or null when there's no file. */
export function addServer(existing: string | null, name: string, entry: ServerEntry): AddResult {
  if (existing === null || existing.trim() === "") {
    return { kind: "added", text: `${JSON.stringify({ mcpServers: { [name]: entry } }, null, 2)}\n` };
  }
  let config: unknown;
  try {
    config = JSON.parse(existing);
  } catch {
    return { kind: "broken", reason: "it isn't valid JSON" };
  }
  if (!isObject(config)) return { kind: "broken", reason: "it isn't a JSON object" };
  const servers = config.mcpServers ?? {};
  if (!isObject(servers)) return { kind: "broken", reason: '"mcpServers" isn\'t a JSON object' };
  if (Object.hasOwn(servers, name)) {
    return JSON.stringify(servers[name]) === JSON.stringify(entry) ? { kind: "already" } : { kind: "taken" };
  }
  const indent = /\n([ \t]+)"/.exec(existing)?.[1] ?? "  ";
  const updated = { ...config, mcpServers: { ...servers, [name]: entry } };
  return { kind: "added", text: `${JSON.stringify(updated, null, indent)}\n` };
}

/** The lines that will be added, to show before asking. */
export function preview(name: string, entry: ServerEntry): string {
  return JSON.stringify({ [name]: entry }, null, 2);
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
