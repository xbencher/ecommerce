import {
  defaultTheme,
  motion,
  palette,
  semanticRoles,
  themeColorSchemes,
  themeNames,
  themes,
  typography,
  type PaletteName,
  type ThemeName,
} from "../tokens.ts";

export const TOKENS_CSS_PATH = "src/styles/tokens.css";

function themeBlock(theme: ThemeName): string {
  const selector =
    theme === defaultTheme ? `:root,\n[data-theme="${theme}"]` : `[data-theme="${theme}"]`;
  const lines = semanticRoles.map((role) => {
    const paletteName: PaletteName = themes[theme][role];
    return `  --${role}: var(--color-${paletteName});`;
  });
  const scheme = themeColorSchemes[theme];
  return `${selector} {\n  color-scheme: ${scheme};\n${lines.join("\n")}\n}`;
}

/** Renders tokens.css from tokens.ts. Output is Prettier-stable. */
export function renderTokensCss(): string {
  const paletteLines = Object.entries(palette).map(
    ([name, hex]) => `  --color-${name}: ${hex.toLowerCase()};`,
  );
  const semanticLines = semanticRoles.map((role) => `  --color-${role}: var(--${role});`);

  return `/* GENERATED from src/tokens.ts by \`pnpm --filter @repo/ui gen:tokens\`. Do not edit. */

/* Brand palette. Tailwind's default colours are removed so only brand tokens exist. */
@theme {
  --color-*: initial;
${paletteLines.join("\n")}

  --font-display: var(--font-inter), "Inter", ui-sans-serif, system-ui, sans-serif;
  --font-sans: var(--font-inter), "Inter", ui-sans-serif, system-ui, sans-serif;
  --tracking-label: ${typography.labelTracking};
  --ease-standard: ${motion.easeStandard};
  --ease-decelerate: ${motion.easeDecelerate};
  --ease-reveal: ${motion.easeReveal};
  --duration-fast: ${String(motion.durationFastMs)}ms;
  --duration-base: ${String(motion.durationBaseMs)}ms;
  --duration-slow: ${String(motion.durationSlowMs)}ms;
  --duration-reveal: ${String(motion.durationRevealMs)}ms;
}

/* Semantic roles resolve per theme at runtime, so utilities follow [data-theme] scopes. */
@theme inline {
${semanticLines.join("\n")}
}

${themeNames.map(themeBlock).join("\n\n")}
`;
}
