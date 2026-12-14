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
  // Storefront (street / ink themes). Blaze is the brand orange: large shapes and bands only,
  // always with onyx text on it (3.7:1 on white is too low for small text). Blaze-deep is the
  // same hue dark enough for links and small text on white (5.4:1).
  blaze: "#F04A12",
  "blaze-deep": "#C2380A",
  ash: "#F4F4F4",
  graphite: "#5C5C5C",
  steel: "#767676",
  smoke: "#9A9A9A",
  concrete: "#D9D9D9",
} as const satisfies Record<string, HexColor>;

export type PaletteName = keyof typeof palette;

export const semanticRoles = [
  "surface",
  "surface-raised",
  "field",
  "fg",
  "fg-muted",
  "accent",
  "on-accent",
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

/**
 * Ivory and Noir are the admin's quiet themes. Street (white, black, orange) is the storefront's
 * page theme and Ink its black bands; the storefront sets `data-theme` on its root.
 */
export const themeNames = ["ivory", "noir", "street", "ink"] as const;
export type ThemeName = (typeof themeNames)[number];

/** Ivory is the default (applied on :root); every theme also applies to a `[data-theme]` subtree. */
export const defaultTheme: ThemeName = "ivory";

/** For `color-scheme`, so form controls and scrollbars match. */
export const themeSchemes = {
  ivory: "light",
  noir: "dark",
  street: "light",
  ink: "dark",
} satisfies Record<ThemeName, "light" | "dark">;

export const themes = {
  ivory: {
    surface: "ivory",
    "surface-raised": "pearl",
    field: "pearl",
    fg: "onyx",
    "fg-muted": "stone",
    accent: "champagne",
    "on-accent": "onyx",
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
    "on-accent": "onyx",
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
  street: {
    surface: "pearl",
    "surface-raised": "ash",
    field: "pearl",
    fg: "onyx",
    "fg-muted": "graphite",
    accent: "blaze",
    "on-accent": "onyx",
    link: "blaze-deep",
    "border-strong": "steel",
    "border-subtle": "concrete",
    focus: "blaze-deep",
    primary: "onyx",
    "on-primary": "pearl",
    "primary-hover": "blaze-deep",
    "on-primary-hover": "pearl",
    sale: "blaze-deep",
    "on-sale": "pearl",
    success: "success",
    error: "error",
  },
  ink: {
    surface: "onyx",
    "surface-raised": "onyx",
    field: "onyx",
    fg: "pearl",
    "fg-muted": "smoke",
    accent: "blaze",
    "on-accent": "onyx",
    link: "blaze",
    "border-strong": "smoke",
    "border-subtle": "graphite",
    focus: "blaze",
    primary: "blaze",
    "on-primary": "onyx",
    "primary-hover": "pearl",
    "on-primary-hover": "onyx",
    sale: "blaze",
    "on-sale": "onyx",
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
 * `accent` never carries text itself: it is a fill (bands, badges, shapes) with `on-accent`
 * text on it. `border-subtle` is decorative only and must never be the only boundary of a
 * control.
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
  { fg: "on-accent", bg: "accent", min: AA_TEXT, use: "text on accent bands and badges" },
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
