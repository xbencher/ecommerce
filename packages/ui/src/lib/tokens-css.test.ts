import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { palette, semanticRoles, themeNames } from "../tokens.ts";
import { renderTokensCss, TOKENS_CSS_PATH } from "./tokens-css.ts";

describe("tokens.css", () => {
  const css = renderTokensCss();

  it("is up to date with tokens.ts (run `pnpm --filter @repo/ui gen:tokens`)", () => {
    const onDisk = readFileSync(path.join(import.meta.dirname, "../..", TOKENS_CSS_PATH), "utf8");
    expect(onDisk).toBe(css);
  });

  it("declares every palette colour and removes Tailwind's defaults", () => {
    expect(css).toContain("--color-*: initial;");
    for (const [name, hex] of Object.entries(palette)) {
      expect(css).toContain(`--color-${name}: ${hex.toLowerCase()};`);
    }
  });

  it("maps every semantic role in every theme", () => {
    for (const role of semanticRoles) {
      expect(css).toContain(`--color-${role}: var(--${role});`);
      const occurrences = css.split(`  --${role}: var(--color-`).length - 1;
      expect(occurrences).toBe(themeNames.length);
    }
  });

  it("applies Ivory by default and Noir to scoped subtrees", () => {
    expect(css).toContain(':root,\n[data-theme="ivory"] {');
    expect(css).toContain('[data-theme="noir"] {\n  color-scheme: dark;');
  });
});
