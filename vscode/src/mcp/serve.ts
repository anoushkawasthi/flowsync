// Runs the decision server over stdio: one JSON-RPC message per line.
import { readdir, readFile, stat } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import type { Readable, Writable } from "node:stream";
import { DECISIONS_FOLDER, type DecisionFile, type ReadResult, readDecisions } from "../core/decisions";
import { answer } from "../core/mcp";

/** Reads the project's decision files from disk, fresh for every call. */
export async function loadFromDisk(root: string): Promise<ReadResult> {
  const folder = join(root, DECISIONS_FOLDER);
  let names: string[];
  try {
    names = (await readdir(folder)).filter((n) => n.endsWith(".json"));
  } catch {
    return { decisions: [], problems: [] };
  }
  const files: DecisionFile[] = [];
  const unread: ReadResult["problems"] = [];
  for (const name of names) {
    try {
      files.push({ name, text: await readFile(join(folder, name), "utf8") });
    } catch {
      unread.push({ file: name, message: `${name} was skipped: it couldn't be read.` });
    }
  }
  const read = readDecisions(files);
  return { decisions: read.decisions, problems: [...unread, ...read.problems] };
}

/** The folder that has `.buildberry/decisions`, looking up from `start`, or `start` itself. */
export async function findProject(start: string): Promise<string> {
  for (let dir = resolve(start); ; dir = dirname(dir)) {
    try {
      if ((await stat(join(dir, DECISIONS_FOLDER))).isDirectory()) return dir;
    } catch {}
    if (dirname(dir) === dir) return resolve(start);
  }
}

export function serve(input: Readable, output: Writable, load: () => Promise<ReadResult>): Promise<void> {
  const lines = createInterface({ input, crlfDelay: Number.POSITIVE_INFINITY });
  let queue = Promise.resolve();
  lines.on("line", (line) => {
    if (line.trim() === "") return;
    queue = queue.then(async () => {
      let message: unknown;
      try {
        message = JSON.parse(line);
      } catch {
        output.write(
          `${JSON.stringify({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Not JSON." } })}\n`,
        );
        return;
      }
      const reply = await answer(message, load);
      if (reply) output.write(`${JSON.stringify(reply)}\n`);
    });
  });
  return new Promise((done) => lines.on("close", () => void queue.then(done)));
}
