import { describe, expect, it } from "vitest";
import manifest from "../manifest.json" with { type: "json" };

describe("the manifest", () => {
  it("asks only for the side panel, storage and Meet's pages", () => {
    expect(manifest.permissions).toEqual(["sidePanel", "storage"]);
    expect(manifest.host_permissions).toEqual(["https://meet.google.com/*"]);
    expect(manifest.content_scripts.flatMap((s) => s.matches)).toEqual(["https://meet.google.com/*"]);
  });

  it("has nothing that lets other pages or code in", () => {
    const keys = Object.keys(manifest);
    for (const key of [
      "optional_permissions",
      "optional_host_permissions",
      "externally_connectable",
      "web_accessible_resources",
      "content_security_policy",
      "sandbox",
    ]) {
      expect(keys).not.toContain(key);
    }
  });

  it("is Manifest V3", () => {
    expect(manifest.manifest_version).toBe(3);
  });
});
