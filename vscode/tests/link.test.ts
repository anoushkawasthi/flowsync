import { describe, expect, it } from "vitest";
import { decisionLink } from "../src/core/link";

describe("the link to a decision", () => {
  it("goes to the decision page at the address in the setting", () => {
    expect(decisionLink("https://board.example.com", "decision-rest-api")).toBe(
      "https://board.example.com/decision?id=decision-rest-api",
    );
    expect(decisionLink(" https://board.example.com/ ", "decision-rest-api")).toBe(
      "https://board.example.com/decision?id=decision-rest-api",
    );
    expect(decisionLink("http://localhost:3000/team/", "decision-a")).toBe(
      "http://localhost:3000/team/decision?id=decision-a",
    );
  });

  it("drops the address's own query and fragment", () => {
    expect(decisionLink("https://board.example.com/?next=https://evil.example#x", "decision-a")).toBe(
      "https://board.example.com/decision?id=decision-a",
    );
  });

  it("refuses anything that isn't a plain web address", () => {
    for (const address of [
      "",
      "board.example.com",
      "javascript:alert(1)",
      "command:workbench.action.terminal.new",
      "file:///etc/passwd",
      "vscode://settings",
      "https://user:pass@board.example.com",
    ]) {
      expect(decisionLink(address, "decision-a"), address).toBeNull();
    }
  });

  it("can't be sent somewhere else by the decision's id", () => {
    for (const id of ["decision-a&next=x", "../../evil", "decision-a#x", "//evil.example", "decision-A"]) {
      expect(decisionLink("https://board.example.com", id), id).toBeNull();
    }
  });
});
