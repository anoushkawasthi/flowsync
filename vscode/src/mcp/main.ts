// Starts the decision server: `node mcp.js [--root <project folder>]`.
// Without --root it looks for the project from the folder it was started in.
import { findProject, loadFromDisk, serve } from "./serve";

async function main(): Promise<void> {
  const at = process.argv.indexOf("--root");
  const start = at >= 0 && process.argv[at + 1] ? (process.argv[at + 1] as string) : process.cwd();
  const root = await findProject(start);
  await serve(process.stdin, process.stdout, () => loadFromDisk(root));
}

void main();
