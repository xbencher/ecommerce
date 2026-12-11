import { describe, expect, it } from "vitest";

import { contrastRequirements, palette, themeNames, themes } from "../tokens.ts";
import { contrastRatio, isHexColor } from "./contrast.ts";

describe("contrastRatio", () => {
  it("matches the WCAG reference values", () => {
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21, 5);
    expect(contrastRatio("#FFFFFF", "#FFFFFF")).toBeCloseTo(1, 5);
    expect(contrastRatio("#777777", "#FFFFFF")).toBeCloseTo(4.48, 2);
  });

  it("is symmetric", () => {
    expect(contrastRatio(palette.onyx, palette.ivory)).toBe(
      contrastRatio(palette.ivory, palette.onyx),
    );
  });

  it("rejects malformed colours", () => {
    expect(() => contrastRatio("#FFF", "#000000")).toThrow(RangeError);
  });
});

describe("isHexColor", () => {
  it.each(["#C6A15B", "#c6a15b"])("accepts %s", (value) => {
    expect(isHexColor(value)).toBe(true);
  });

  it.each(["C6A15B", "#C6A", "#C6A15G", "#C6A15B00", "red", "url(x)"])("rejects %s", (value) => {
    expect(isHexColor(value)).toBe(false);
  });
});

describe.each(themeNames)("WCAG 2.2 AA — %s theme", (theme) => {
  it.each(contrastRequirements.map((r) => [`${r.fg} on ${r.bg} (${r.use})`, r] as const))(
    "%s",
    (_name, requirement) => {
      const fg = palette[themes[theme][requirement.fg]];
      const bg = palette[themes[theme][requirement.bg]];
      expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(requirement.min);
    },
  );
});

describe("brand rules", () => {
  it("champagne is decorative only: it fails AA as text on the light surfaces", () => {
    expect(contrastRatio(palette.champagne, palette.ivory)).toBeLessThan(4.5);
    expect(themes.ivory.link).toBe("champagne-deep");
    expect(themes.ivory.fg).not.toBe("champagne");
  });
});
