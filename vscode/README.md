# BuildBerry for VS Code

Shows the decisions your team made in meetings next to the code they're about.

- **The list.** Open the BuildBerry view in the activity bar. The decisions that cover the file you have open come first, under their own heading. Final decisions come before the rest, each with its status. The list follows the files in `.buildberry/decisions/` as they're added, changed or removed.
- **A decision.** Click it, or press Enter. When the setting `buildberry.siteAddress` has the board's address, its page opens there, where you can hear the moment it was made. Otherwise its text opens in the editor. Right-click for "Show Text in VS Code".
- **Coding agents.** Run "BuildBerry: Let Coding Agents Read Decisions" from the Command Palette, or from the `...` menu of the view. It shows what it will add to the project's `.mcp.json`, and asks first. Agents then get two tools: `search` (by words or by file) and `read`. This works only in agents that read `.mcp.json` and can run Node. The entry has a path that works only on your computer, so leave it out if your team commits `.mcp.json`.

It reads only the files in the open project, and makes no calls to the internet.

## Install

```sh
npm ci
npm run package   # makes buildberry-2.0.0.vsix
```

In VS Code, open the Command Palette, run **Extensions: Install from VSIX...** and pick that file.

## Working on it

```sh
npm ci
npm run lint && npm run typecheck && npm test && npm run build
```

The names people see come from `contracts/brand.json`; `npm run brand` copies them into `package.json`.
