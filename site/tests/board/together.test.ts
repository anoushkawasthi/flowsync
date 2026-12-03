// Pages on the real program: they all show the same board, and one that was away catches up.
import { type ChildProcess, spawn } from "node:child_process";
import { createServer } from "node:net";
import path from "node:path";
import { afterAll, beforeAll, expect, test, vi } from "vitest";
import { sceneOf } from "@/components/board/scene";
import { Connection } from "@/lib/connection";

const SITE = path.join(import.meta.dirname, "../..");
const wait = { timeout: 40_000, interval: 50 };

const freePort = () =>
  new Promise<number>((found) => {
    const server = createServer().listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => found(typeof address === "object" && address ? address.port : 0));
    });
  });

let program: ChildProcess;
let port: number;
const pages: Connection[] = [];
const open = () => {
  const page = new Connection(() => `ws://127.0.0.1:${port}/api/live`);
  pages.push(page);
  page.open();
  return page;
};
const board = (page: Connection) => {
  const { agent, point, slot, rows, talk } = sceneOf(page.now());
  return { agent, point, slot, rows: rows.map(({ undo, ...row }) => row), talk };
};

beforeAll(async () => {
  port = await freePort();
  const run = [
    "run",
    "--frozen",
    "--project",
    "../agent",
    "python",
    "tests/program.py",
    "--until",
    "question",
    "--speed",
    "0",
  ];
  program = spawn("uv", run, {
    cwd: SITE,
    env: { ...process.env, BUILDBERRY_HUB_PORT: String(port) },
    stdio: "ignore",
    detached: true,
  });
}, 30_000);

afterAll(() => {
  for (const page of pages) page.close();
  if (program.pid) process.kill(-program.pid, "SIGTERM");
});

test("two pages show the same board, and one that was away catches up", { timeout: 120_000 }, async () => {
  const [laptop, projector] = [open(), open()];
  await vi.waitFor(() => {
    expect(sceneOf(laptop.now()).slot?.kind).toBe("question");
    expect(sceneOf(projector.now()).slot?.kind).toBe("question");
  }, wait);
  expect(board(laptop)).toEqual(board(projector));

  projector.close(); // its line is gone while the question is answered
  const [question] = laptop.now().questions;
  laptop.ask({ type: "answer_final", by: null, question: question.id, answer: "final" });
  await vi.waitFor(() => expect(sceneOf(laptop.now()).rows[0].tag).toBe("Final"), wait);
  expect(sceneOf(projector.now()).rows[0].tag).toBe("Final?");

  projector.open();
  await vi.waitFor(() => expect(sceneOf(projector.now()).rows[0].tag).toBe("Final"), wait);
  expect(projector.now().cards).toEqual(laptop.now().cards);

  projector.ask({ type: "ask", text: "API ke liye kya decide hua tha?" });
  await vi.waitFor(() => {
    expect(sceneOf(laptop.now()).agent.word).toBe("Speaking");
    expect(sceneOf(projector.now()).agent.word).toBe("Speaking");
  }, wait);
  laptop.ask({ type: "stop_speaking" });
  await vi.waitFor(() => expect(projector.now().answers.at(-1)?.voice).toBe("cut_off"), wait);
  await vi.waitFor(() => expect(board(laptop)).toEqual(board(projector)), wait);
});
