import { describe, expect, it } from "vitest";

import { formatSize } from "./format";

describe("formatSize", () => {
  it("choisit l'unité qui reste lisible", () => {
    expect(formatSize(512)).toBe("512 o");
    expect(formatSize(2048)).toBe("2.0 Ko");
    expect(formatSize(25 * 1024 * 1024)).toBe("25.0 Mo");
  });
});
