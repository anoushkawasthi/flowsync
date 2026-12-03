// @vitest-environment jsdom
import { render } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { Tour } from "@/components/tour/tour";

vi.mock("@buildberry/contracts", async (load) => ({
  ...(await load<typeof import("@buildberry/contracts")>()),
  brand: {
    product: { name: "Plum", label: null },
    agent: { name: "Pip", label: "table helper" },
    site: { name: "Plum Board", label: "board site" },
    pr_check: { name: "Plum Review", label: "code check" },
    extension: { name: "Plum for VS Code", label: "editor add-on" },
    chrome_extension: { name: "Plum for Chrome", label: "browser add-on" },
  },
}));

test.each([true, false])("the names come from the brand file, moving: %s", async (wide) => {
  window.matchMedia = (media: string) =>
    ({
      media,
      matches: !media.includes("reduced-motion") && wide,
      addEventListener() {},
      removeEventListener() {},
    }) as unknown as MediaQueryList;
  const { container } = render(<Tour />);
  const text = container.textContent ?? "";
  for (const name of ["Plum keeps", "Pip listens", "Plum Review leaves", "Plum for Chrome", "table helper"]) {
    expect(text).toContain(name);
  }
  const { brand } = await vi.importActual<typeof import("@buildberry/contracts")>("@buildberry/contracts");
  for (const name of [brand.agent.name, brand.product.name]) {
    expect(text).not.toContain(name);
  }
});
