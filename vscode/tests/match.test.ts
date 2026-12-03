import { describe, expect, it } from "vitest";
import { covers, pathInProject } from "../src/core/match";

describe("patterns", () => {
  it.each([
    ["server/api/**", "server/api/orders.ts", true],
    ["server/api/**", "server/api/v1/deep/x.ts", true],
    ["server/api/**", "server/apix/orders.ts", false],
    ["server/api/*.ts", "server/api/orders.ts", true],
    ["server/api/*.ts", "server/api/v1/orders.ts", false],
    ["**/*.test.ts", "a.test.ts", true],
    ["**/*.test.ts", "web/orders/list.test.ts", true],
    ["web/**/index.ts", "web/index.ts", true],
    ["web/**/index.ts", "web/a/b/index.ts", true],
    ["server/api/orders.ts", "server/api/orders.ts", true],
    ["server/api/orders.ts", "server/api/orders.tsx", false],
    ["server/api/", "server/api/orders.ts", true],
    ["./web/*", "web/page.tsx", true],
    ["a.b", "axb", false],
    ["src/(x)/[id].ts", "src/(x)/[id].ts", true],
  ])("%s on %s is %s", (pattern, file, expected) => {
    expect(covers([pattern], file)).toBe(expected);
  });

  it("takes Windows paths in patterns and files", () => {
    expect(covers(["server\\api\\**"], "server/api/orders.ts")).toBe(true);
    expect(covers(["server/api/**"], "server\\api\\orders.ts")).toBe(true);
  });

  it("ignores empty patterns", () => {
    expect(covers(["", "  "], "anything.ts")).toBe(false);
  });
});

describe("paths in the project", () => {
  it("works on macOS and Linux", () => {
    expect(pathInProject("/home/a/shop", "/home/a/shop/server/api/x.ts")).toBe("server/api/x.ts");
    expect(pathInProject("/home/a/shop/", "/home/a/shop/x.ts")).toBe("x.ts");
    expect(pathInProject("/home/a/shop", "/home/a/shopping/x.ts")).toBeNull();
    expect(pathInProject("/home/a/Shop", "/home/a/shop/x.ts")).toBeNull();
  });

  it("works on Windows, where case doesn't matter", () => {
    expect(pathInProject("c:\\Users\\a\\shop", "C:\\Users\\a\\shop\\server\\api\\x.ts")).toBe("server/api/x.ts");
    expect(pathInProject("C:\\Users\\a\\shop", "C:\\Users\\a\\SHOP\\x.ts")).toBe("x.ts");
    expect(pathInProject("C:\\Users\\a\\shop", "D:\\Users\\a\\shop\\x.ts")).toBeNull();
    expect(pathInProject("\\\\server\\share\\shop", "\\\\server\\share\\shop\\a\\b.ts")).toBe("a/b.ts");
  });
});
