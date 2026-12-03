import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PassThrough } from "node:stream";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { SERVER_NAME } from "../src/core/mcp";
import { findProject, loadFromDisk, serve } from "../src/mcp/serve";
import { sampleFiles } from "./sample";

let root: string;

beforeAll(async () => {
  root = await mkdtemp(join(tmpdir(), "decisions-"));
  const folder = join(root, ".buildberry", "decisions");
  await mkdir(folder, { recursive: true });
  for (const file of sampleFiles) await writeFile(join(folder, file.name), file.text);
  await writeFile(join(folder, "broken.json"), "{");
  await mkdir(join(root, "server", "api"), { recursive: true });
});

afterAll(() => rm(root, { recursive: true, force: true }));

/** Sends messages to the server over stdio, one per line, and returns its replies. */
async function talk(messages: unknown[]): Promise<Record<string, unknown>[]> {
  const input = new PassThrough();
  const output = new PassThrough();
  let written = "";
  output.on("data", (chunk) => {
    written += chunk;
  });
  const done = serve(input, output, () => loadFromDisk(root));
  input.end(`${messages.map((m) => (typeof m === "string" ? m : JSON.stringify(m))).join("\n")}\n`);
  await done;
  return written
    .split("\n")
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

const call = (id: number, name: string, args: unknown) => ({
  jsonrpc: "2.0",
  id,
  method: "tools/call",
  params: { name, arguments: args },
});
const textOf = (reply: Record<string, unknown> | undefined) =>
  (reply?.result as { content: { text: string }[] } | undefined)?.content[0]?.text;

describe("the decision server over MCP", () => {
  it("starts up and lists the two tools", async () => {
    const replies = await talk([
      { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {} } },
      { jsonrpc: "2.0", method: "notifications/initialized" },
      { jsonrpc: "2.0", id: 2, method: "tools/list" },
    ]);
    expect(replies).toHaveLength(2);
    expect(replies[0]?.result).toMatchObject({
      protocolVersion: "2025-06-18",
      capabilities: { tools: {} },
      serverInfo: { name: SERVER_NAME },
    });
    const tools = (replies[1]?.result as { tools: { name: string }[] } | undefined)?.tools ?? [];
    expect(tools.map((t) => t.name)).toEqual(["search", "read"]);
  });

  it("searches by words and by file, final ones first", async () => {
    const [byWords, byFile, all] = await talk([
      call(1, "search", { query: "photos" }),
      call(2, "search", { file: "server/api/orders.ts" }),
      call(3, "search", {}),
    ]);
    expect(textOf(byWords)).toMatch(
      /^decision-photos-in-object-storage \(final\)[\s\S]*decision-photos-on-disk \(replaced\)/,
    );
    expect(textOf(byWords)).toContain("Replaced by decision-photos-in-object-storage.");
    const ids = (text: string | undefined) => [...(text ?? "").matchAll(/^(decision-[a-z0-9-]+) /gm)].map((m) => m[1]);
    expect(ids(textOf(byFile))).toEqual(["decision-poll-for-orders", "decision-rest-api"]);
    expect(ids(textOf(all))).toHaveLength(4);
    expect(textOf(all)).toContain("broken.json was skipped: it isn't valid JSON.");
  });

  it("says when nothing matches", async () => {
    const [reply] = await talk([call(1, "search", { query: "kubernetes" })]);
    expect(textOf(reply)).toMatch(/^No decisions match\./);
  });

  it("reads one decision in full", async () => {
    const [reply, missing] = await talk([call(1, "read", { id: "decision-rest-api" }), call(2, "read", { id: "x" })]);
    const decision = JSON.parse(textOf(reply) ?? "");
    expect(decision).toMatchObject({ id: "decision-rest-api", choice: "The API is REST.", status: "final" });
    expect(decision.rejected).toEqual([{ option: "GraphQL", why: "Too much work for three screens." }]);
    expect(missing?.result).toMatchObject({ isError: true });
  });

  it("answers bad messages with errors and keeps going", async () => {
    const replies = await talk([
      "{oops",
      { jsonrpc: "2.0", id: 1, method: "nothing" },
      { jsonrpc: "2.0", id: 2, method: "ping" },
    ]);
    expect(replies[0]).toMatchObject({ id: null, error: { code: -32700 } });
    expect(replies[1]).toMatchObject({ id: 1, error: { code: -32601 } });
    expect(replies[2]).toEqual({ jsonrpc: "2.0", id: 2, result: {} });
  });

  it("finds the project from a folder inside it", async () => {
    expect(await findProject(join(root, "server", "api"))).toBe(root);
  });
});
