// Copies the names people see from contracts/brand.json into package.json.
//   node scripts/brand.mjs           write them
//   node scripts/brand.mjs --check   fail if package.json is out of date
import { readFileSync, writeFileSync } from "node:fs";

const brand = JSON.parse(readFileSync(new URL("../../contracts/brand.json", import.meta.url), "utf8"));
const file = new URL("../package.json", import.meta.url);
const before = readFileSync(file, "utf8");
const manifest = JSON.parse(before);
const product = brand.product.name;
const c = manifest.contributes;

manifest.displayName = brand.extension.name;
manifest.description = `See the decisions behind the file you have open, from ${product} meetings.`;
c.viewsContainers.activitybar[0].title = product;
c.viewsWelcome[0].contents =
  `No decisions in this project yet. When ${brand.agent.name} hears a final decision in a meeting, ` +
  "it's saved in .buildberry/decisions and shows up here.";
for (const command of c.commands) command.category = product;
c.configuration.title = product;
c.configuration.properties["buildberry.siteAddress"].markdownDescription =
  `The address of ${brand.site.name}, such as \`https://board.example.com\`. ` +
  "When it's empty, a decision opens as text in VS Code.";

const after = `${JSON.stringify(manifest, null, 2)}\n`;
if (process.argv.includes("--check")) {
  if (after !== before) {
    console.error("package.json doesn't have the names from contracts/brand.json. Run: npm run brand");
    process.exit(1);
  }
} else if (after !== before) {
  writeFileSync(file, after);
}
