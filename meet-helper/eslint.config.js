import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    // Chrome runs these as plain scripts. `page.js` uses `meet.js` and `shots.js` uses `screen.js`, which the manifest
    // loads before them.
    files: ["addon/*.js"],
    languageOptions: { sourceType: "script", globals: { ...globals.browser, chrome: "readonly" } },
  },
  { files: ["addon/meet.js"], rules: { "no-unused-vars": ["error", { varsIgnorePattern: "^handButton$" }] } },
  { files: ["addon/page.js"], languageOptions: { globals: { handButton: "readonly" } } },
  { files: ["addon/screen.js"], rules: { "no-unused-vars": ["error", { varsIgnorePattern: "^sharedVideo$" }] } },
  { files: ["addon/shots.js"], languageOptions: { globals: { sharedVideo: "readonly" } } },
  { files: ["tests/*.js"], languageOptions: { globals: globals.node } },
];
