import { describe, expect, it } from "vitest";
import { addServer, preview } from "../src/core/mcpConfig";

const entry = { command: "node", args: ["/home/a/.config/Code/User/globalStorage/x/mcp.js"] };

describe("adding the server to .mcp.json", () => {
  it("makes the file when there is none", () => {
    const result = addServer(null, "decisions", entry);
    expect(result.kind).toBe("added");
    if (result.kind === "added") expect(JSON.parse(result.text)).toEqual({ mcpServers: { decisions: entry } });
  });

  it("keeps everything that's there already, in its order and indent", () => {
    const existing = `{\n    "mcpServers": {\n        "db": { "command": "uvx", "args": ["db-server"], "env": { "A": "1" } }\n    },\n    "other": true\n}\n`;
    const result = addServer(existing, "decisions", entry);
    expect(result.kind).toBe("added");
    if (result.kind !== "added") return;
    const config = JSON.parse(result.text);
    expect(config).toEqual({
      mcpServers: { db: { command: "uvx", args: ["db-server"], env: { A: "1" } }, decisions: entry },
      other: true,
    });
    expect(Object.keys(config.mcpServers)).toEqual(["db", "decisions"]);
    expect(result.text).toContain('\n    "mcpServers"');
  });

  it("adds mcpServers to a file that has other things only", () => {
    const result = addServer('{ "other": 1 }', "decisions", entry);
    if (result.kind !== "added") throw new Error(result.kind);
    expect(JSON.parse(result.text)).toEqual({ other: 1, mcpServers: { decisions: entry } });
  });

  it("never overwrites a server with the same name", () => {
    const existing = JSON.stringify({ mcpServers: { decisions: { command: "python", args: ["mine.py"] } } });
    expect(addServer(existing, "decisions", entry)).toEqual({ kind: "taken" });
  });

  it("does nothing when it's there already", () => {
    expect(addServer(JSON.stringify({ mcpServers: { decisions: entry } }), "decisions", entry)).toEqual({
      kind: "already",
    });
  });

  it("leaves a broken file alone", () => {
    expect(addServer("{ nope", "decisions", entry)).toEqual({ kind: "broken", reason: "it isn't valid JSON" });
    expect(addServer("[]", "decisions", entry).kind).toBe("broken");
    expect(addServer('{ "mcpServers": [] }', "decisions", entry).kind).toBe("broken");
  });

  it("shows what it will add", () => {
    expect(JSON.parse(preview("decisions", entry))).toEqual({ decisions: entry });
  });
});
