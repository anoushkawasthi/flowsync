// Copies the names people see from contracts/brand.json into manifest.json.
//   node scripts/brand.mjs           write them
//   node scripts/brand.mjs --check   fail if manifest.json is out of date
import { readFileSync, writeFileSync } from "node:fs";

const brand = JSON.parse(readFileSync(new URL("../../contracts/brand.json", import.meta.url), "utf8"));
const file = new URL("../manifest.json", import.meta.url);
const before = readFileSync(file, "utf8");
const manifest = JSON.parse(before);

manifest.name = brand.chrome_extension.name;
manifest.description = `Opens ${brand.site.name} in a panel beside your Google Meet call.`;
manifest.action.default_title = `Open ${brand.site.name}`;

const after = `${JSON.stringify(manifest, null, 2)}\n`;
if (process.argv.includes("--check")) {
  if (after !== before) {
    console.error("manifest.json doesn't have the names from contracts/brand.json. Run: npm run brand");
    process.exit(1);
  }
} else if (after !== before) {
  writeFileSync(file, after);
}
