// The decision server's tools and its JSON-RPC messages, as used by MCP over stdio.
import { brand } from "@buildberry/contracts";
import type { ReadResult, SharedDecision } from "./decisions";
import { statusWords } from "./decisions";
import { covers } from "./match";
import { sortDecisions } from "./sort";

export const SERVER_VERSION = "2.0.0";
const VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];

/** The name the server goes by, in `.mcp.json` and to the agent. */
export const SERVER_NAME = brand.product.name.toLowerCase().replace(/[^a-z0-9]+/g, "-");

const TOOLS = [
  {
    name: "search",
    title: "Search decisions",
    description:
      `Finds the decisions the team made in ${brand.product.name} meetings for this project. ` +
      "Give words to look for, a file path from the top of the repo to get the decisions that cover it, or both. " +
      "With neither, lists every decision. Final decisions come first.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Words to look for, such as `photos storage`." },
        file: { type: "string", description: "A path from the top of the repo, such as `server/api/orders.ts`." },
      },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "read",
    title: "Read a decision",
    description:
      "Reads one decision in full, as JSON: what was chosen, why, what else was considered and what it covers.",
    inputSchema: {
      type: "object",
      properties: { id: { type: "string", description: "The decision's id, such as `decision-rest-api`." } },
      required: ["id"],
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
];

export interface SearchInput {
  query?: string;
  file?: string;
}

export function searchDecisions(decisions: readonly SharedDecision[], input: SearchInput): SharedDecision[] {
  const words = (input.query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const file = input.file?.trim() || null;
  return sortDecisions(decisions).filter((d) => {
    if (file !== null && !covers(d.covers.files, file)) return false;
    const text = [
      d.id,
      d.title,
      d.choice,
      d.why,
      ...d.rejected.flatMap((r) => [r.option, r.why]),
      ...d.covers.files,
      ...d.covers.areas,
    ]
      .join(" ")
      .toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

function searchText(found: readonly SharedDecision[], read: ReadResult): string {
  const lines =
    found.length === 0
      ? [read.decisions.length === 0 ? "This project has no decisions yet." : "No decisions match."]
      : found.map((d) =>
          [
            `${d.id} (${statusWords(d.status)}): ${d.title}`,
            `  ${d.choice}`,
            ...(d.replaced_by ? [`  Replaced by ${d.replaced_by}.`] : []),
            ...(d.covers.files.length ? [`  Covers ${d.covers.files.join(", ")}`] : []),
          ].join("\n"),
        );
  return [...lines, ...read.problems.map((p) => p.message)].join("\n");
}

interface ToolResult {
  content: { type: "text"; text: string }[];
  isError?: boolean;
}

export async function callTool(name: unknown, args: unknown, load: () => Promise<ReadResult>): Promise<ToolResult> {
  const input = typeof args === "object" && args !== null ? (args as Record<string, unknown>) : {};
  const text = (value: string, isError = false): ToolResult => ({
    content: [{ type: "text", text: value }],
    ...(isError ? { isError } : {}),
  });
  if (name === "search") {
    const query = input.query;
    const file = input.file;
    if ((query !== undefined && typeof query !== "string") || (file !== undefined && typeof file !== "string")) {
      return text("query and file must be text.", true);
    }
    const read = await load();
    return text(searchText(searchDecisions(read.decisions, { query, file }), read));
  }
  if (name === "read") {
    if (typeof input.id !== "string") return text("Give the decision's id.", true);
    const read = await load();
    const decision = read.decisions.find((d) => d.id === input.id);
    if (!decision) return text(`There's no decision with the id ${input.id}.`, true);
    return text(JSON.stringify(decision, null, 2));
  }
  return text(`There's no tool named ${String(name)}.`, true);
}

type Id = string | number | null;
type Reply = { jsonrpc: "2.0"; id: Id } & ({ result: unknown } | { error: { code: number; message: string } });

/** Answers one JSON-RPC message, or returns null for a notification. */
export async function answer(message: unknown, load: () => Promise<ReadResult>): Promise<Reply | null> {
  if (typeof message !== "object" || message === null || Array.isArray(message)) {
    return { jsonrpc: "2.0", id: null, error: { code: -32600, message: "Not a JSON-RPC request." } };
  }
  const { id, method, params } = message as { id?: Id; method?: unknown; params?: Record<string, unknown> };
  if (id === undefined) return null;
  const ok = (result: unknown): Reply => ({ jsonrpc: "2.0", id, result });
  switch (method) {
    case "initialize": {
      const asked = params?.protocolVersion;
      return ok({
        protocolVersion: typeof asked === "string" && VERSIONS.includes(asked) ? asked : VERSIONS[0],
        capabilities: { tools: {} },
        serverInfo: { name: SERVER_NAME, title: `${brand.product.name} decisions`, version: SERVER_VERSION },
      });
    }
    case "ping":
      return ok({});
    case "tools/list":
      return ok({ tools: TOOLS });
    case "tools/call":
      return ok(await callTool(params?.name, params?.arguments, load));
    default:
      return { jsonrpc: "2.0", id, error: { code: -32601, message: `Unknown method: ${String(method)}` } };
  }
}
