// Matches a file against a decision's `covers.files` patterns. `*` is any name, `**` is any folders.

/** Turns a path into the repo's form: forward slashes, no `./` or `/` in front. */
export function repoPath(path: string): string {
  return path
    .replaceAll("\\", "/")
    .replace(/^(\.\/)+/, "")
    .replace(/^\/+/, "");
}

/**
 * The path of a file from the project's top folder, in the repo's form, or null if it's outside.
 * Works with Windows paths, where drive letters and names don't care about case.
 */
export function pathInProject(projectPath: string, filePath: string): string | null {
  const windows = /^[a-zA-Z]:[\\/]/.test(projectPath) || projectPath.startsWith("\\\\");
  const top = projectPath.replaceAll("\\", "/").replace(/\/+$/, "");
  const file = filePath.replaceAll("\\", "/");
  const same = (a: string, b: string) => (windows ? a.toLowerCase() === b.toLowerCase() : a === b);
  if (!same(file.slice(0, top.length + 1), `${top}/`)) return null;
  const rest = file.slice(top.length + 1);
  return rest === "" ? null : rest;
}

const cache = new Map<string, RegExp>();

export function patternToRegExp(pattern: string): RegExp {
  let p = repoPath(pattern.trim());
  if (p.endsWith("/")) p += "**";
  const known = cache.get(p);
  if (known) return known;
  let source = "";
  for (let i = 0; i < p.length; ) {
    if (p.startsWith("**/", i)) {
      source += "(?:.*/)?";
      i += 3;
    } else if (p.startsWith("/**", i) && i + 3 === p.length) {
      source += "(?:/.*)?";
      i += 3;
    } else if (p.startsWith("**", i)) {
      source += ".*";
      i += 2;
    } else if (p[i] === "*") {
      source += "[^/]*";
      i += 1;
    } else {
      source += (p[i] as string).replace(/[.+?^${}()|[\]\\]/g, "\\$&");
      i += 1;
    }
  }
  const regExp = new RegExp(`^${source}$`);
  cache.set(p, regExp);
  return regExp;
}

/** Whether a file, given as a path from the project's top folder, matches any of the patterns. */
export function covers(patterns: readonly string[], file: string): boolean {
  const path = repoPath(file);
  return patterns.some((pattern) => pattern.trim() !== "" && patternToRegExp(pattern).test(path));
}
