// Builds the folder that people load into Chrome, in dist/.
//   node scripts/build.mjs         the folder
//   node scripts/build.mjs --zip   the folder, and buildberry-chrome-<version>.zip beside it
// BUILDBERRY_PAGE=board shows the site's /board instead of /meet in the panel.
import { copyFileSync, cpSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { build } from "esbuild";
import { zipFolder } from "./zip.mjs";

const page = process.env.BUILDBERRY_PAGE ?? "meet";
if (!/^[a-z]+$/.test(page)) throw new Error(`BUILDBERRY_PAGE must be a word, not ${page}`);

rmSync("dist", { recursive: true, force: true });
mkdirSync("dist/fonts", { recursive: true });
await build({
  entryPoints: ["src/worker.ts", "src/content.ts", "src/panel.ts", "src/options.ts"],
  outdir: "dist",
  bundle: true,
  format: "iife",
  target: "chrome116",
  loader: { ".svg": "text" },
  define: { PANEL_PAGE: JSON.stringify(page) },
  logLevel: "warning",
});
cpSync("static", "dist", { recursive: true });
cpSync("icons", "dist/icons", { recursive: true });
copyFileSync("../design/look/marks/buildberry.svg", "dist/icons/mark.svg");
copyFileSync("../site/src/app/fonts/familjen-grotesk.woff2", "dist/fonts/familjen-grotesk.woff2");
copyFileSync("../site/licences/OFL-Familjen-Grotesk.txt", "dist/fonts/OFL-Familjen-Grotesk.txt");
copyFileSync("manifest.json", "dist/manifest.json");

if (process.argv.includes("--zip")) {
  const { version } = JSON.parse(readFileSync("manifest.json", "utf8"));
  const name = `buildberry-chrome-${version}.zip`;
  zipFolder("dist", name);
  console.log(`Made dist/ and ${name}`);
}
