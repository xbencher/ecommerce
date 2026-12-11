/**
 * Design tokens — the single source of truth.
 *
 * `src/styles/tokens.css` is generated from this file (`pnpm --filter @repo/ui gen:tokens`)
 * and a test fails if the two drift apart. Components use the *semantic* roles only
 * (`bg-surface`, `text-fg-muted`, …) so they render correctly in both themes; raw palette
 * names are for one-off brand moments and are never hardcoded as hex in components.
 */

export type HexColor = `#${string}`;

export const palette = {
  onyx: "#0B0B0C",
  ivory: "#F7F3EC",
  pearl: "#FFFFFF",
  champagne: "#C6A15B",
  "champagne-deep": "#7A5C24",
  bordeaux: "#5A1E2B",
  taupe: "#8C7B6B",
  stone: "#5E554D",
  mist: "#E8E2D9",
  success: "#2F5D3A",
  error: "#8B1E1E",
  // Status tints for the Noir theme: the brand success/error fail AA on onyx (2.6:1 / 2.2:1).
  "success-light": "#7FB98D",
  "error-light": "#D98C8C",
} as const satisfies Record<string, HexColor>;

export type PaletteName = keyof typeof palette;

export const semanticRoles = [
  "surface",
  "surface-raised",
  "field",
  "fg",
  "fg-muted",
  "accent",
  "link",
  "border-strong",
  "border-subtle",
  "focus",
  "primary",
  "on-primary",
  "primary-hover",
  "on-primary-hover",
  "sale",
  "on-sale",
  "success",
  "error",
] as const;

export type SemanticRole = (typeof semanticRoles)[number];

export const themeNames = ["ivory", "noir"] as const;
export type ThemeName = (typeof themeNames)[number];

/** Ivory is the default (applied on :root); Noir applies to any `[data-theme="noir"]` subtree. */
export const defaultTheme: ThemeName = "ivory";

export const themes = {
  ivory: {
    surface: "ivory",
    "surface-raised": "pearl",
    field: "pearl",
    fg: "onyx",
    "fg-muted": "stone",
    accent: "champagne",
    link: "champagne-deep",
    "border-strong": "taupe",
    "border-subtle": "mist",
    focus: "champagne-deep",
    primary: "onyx",
    "on-primary": "ivory",
    "primary-hover": "bordeaux",
    "on-primary-hover": "ivory",
    sale: "bordeaux",
    "on-sale": "ivory",
    success: "success",
    error: "error",
  },
  noir: {
    surface: "onyx",
    "surface-raised": "onyx",
    field: "onyx",
    fg: "ivory",
    "fg-muted": "taupe",
    accent: "champagne",
    link: "champagne",
    "border-strong": "taupe",
    "border-subtle": "stone",
    focus: "champagne",
    primary: "champagne",
    "on-primary": "onyx",
    "primary-hover": "ivory",
    "on-primary-hover": "onyx",
    sale: "bordeaux",
    "on-sale": "ivory",
    success: "success-light",
    error: "error-light",
  },
} as const satisfies Record<ThemeName, Record<SemanticRole, PaletteName>>;

/** WCAG 2.2 AA minimums: 4.5:1 for text (1.4.3), 3:1 for UI component boundaries (1.4.11). */
export const AA_TEXT = 4.5;
export const AA_NON_TEXT = 3;

export interface ContrastRequirement {
  readonly fg: SemanticRole;
  readonly bg: SemanticRole;
  readonly min: typeof AA_TEXT | typeof AA_NON_TEXT;
  readonly use: string;
}

/**
 * Every foreground/background pairing components are allowed to render, checked in every theme.
 * `accent` (champagne) and `border-subtle` are decorative only and deliberately absent:
 * they must never carry text or be the only boundary of a control.
 */
export const contrastRequirements: readonly ContrastRequirement[] = [
  ...(["surface", "surface-raised", "field"] as const).flatMap((bg): ContrastRequirement[] => [
    { fg: "fg", bg, min: AA_TEXT, use: "body text" },
    { fg: "fg-muted", bg, min: AA_TEXT, use: "secondary text, labels, placeholders" },
    { fg: "link", bg, min: AA_TEXT, use: "links and accent text" },
    { fg: "success", bg, min: AA_TEXT, use: "success messages" },
    { fg: "error", bg, min: AA_TEXT, use: "error messages" },
    { fg: "border-strong", bg, min: AA_NON_TEXT, use: "control boundaries" },
    { fg: "focus", bg, min: AA_NON_TEXT, use: "focus indicator" },
  ]),
  { fg: "on-primary", bg: "primary", min: AA_TEXT, use: "primary button" },
  { fg: "on-primary-hover", bg: "primary-hover", min: AA_TEXT, use: "primary button hover" },
  { fg: "on-sale", bg: "sale", min: AA_TEXT, use: "sale badge" },
];

export const typography = {
  /** Uppercase tracked labels and navigation. */
  labelTracking: "0.12em",
} as const;

/** Motion: subtle and slow, always ease-out; disabled under `prefers-reduced-motion`. */
export const motion = {
  durationFastMs: 200,
  durationBaseMs: 300,
  durationSlowMs: 400,
  easeOut: "cubic-bezier(0.22, 1, 0.36, 1)",
} as const;
