import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    // Chrome runs these as plain scripts. `page.js` uses `meet.js`, which the manifest loads before it.
    files: ["addon/*.js"],
    languageOptions: { sourceType: "script", globals: { ...globals.browser, chrome: "readonly" } },
  },
  { files: ["addon/meet.js"], rules: { "no-unused-vars": ["error", { varsIgnorePattern: "^handButton$" }] } },
  { files: ["addon/page.js"], languageOptions: { globals: { handButton: "readonly" } } },
  { files: ["tests/*.js"], languageOptions: { globals: globals.node } },
];
