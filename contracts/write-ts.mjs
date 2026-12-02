// Turns one JSON schema on standard input into TypeScript types on standard output.
// `uv run buildberry contracts` runs this. It isn't meant to be run by hand.
import { text } from "node:stream/consumers";
import { compile } from "json-schema-to-typescript";

// A reference with a description beside it would become a copy of its type, such as `Author1`. Inside `allOf` it
// stays a reference.
function keepReferences(part) {
  if (Array.isArray(part)) return part.map(keepReferences);
  if (part === null || typeof part !== "object") return part;
  const { $ref, ...rest } = Object.fromEntries(
    Object.entries(part).map(([name, value]) => [name, keepReferences(value)]),
  );
  if ($ref === undefined) return rest;
  return rest.description === undefined ? { $ref } : { description: rest.description, allOf: [{ $ref }] };
}

const types = await compile(keepReferences(JSON.parse(await text(process.stdin))), "Root", {
  additionalProperties: false,
  bannerComment: "",
  unreachableDefinitions: true,
  style: { printWidth: 110 },
});

process.stdout.write(
  types
    // The library notes on every type where it came from, and makes an empty type for the root.
    .replace(/( \*\n)? \* This interface was referenced by `Root`'s JSON-Schema\n \* via the `definition` "\w+"\.\n/g, "")
    .replace(/^\/\*\*\n \*\/\n/gm, "")
    .replace(/^export interface Root \{[^}]*\}\n/m, "")
    .trimStart(),
);
