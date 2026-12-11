import { describe, expect, it } from "vitest";

import { qrPath } from "./qr.ts";

describe("qrPath", () => {
  it("draws only dark modules inside the symbol", () => {
    const { size, path } = qrPath("otpauth://totp/Maison:a%40b.co?secret=JBSWY3DPEHPK3PXP");
    expect(size).toBeGreaterThanOrEqual(21);
    expect((size - 17) % 4).toBe(0); // valid QR versions are 21, 25, 29, ...
    const cells = [...path.matchAll(/M(\d+) (\d+)h1v1h-1z/g)];
    expect(cells.length).toBeGreaterThan(size);
    expect(cells.map((m) => m[0]).join("")).toBe(path);
    for (const [, x, y] of cells) {
      expect(Number(x)).toBeLessThan(size);
      expect(Number(y)).toBeLessThan(size);
    }
    // Finder pattern: the top-left corner module is always dark.
    expect(path.startsWith("M0 0h1v1h-1z")).toBe(true);
  });
});
