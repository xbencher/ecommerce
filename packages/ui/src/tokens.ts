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
  // Black and pink: near-black surfaces, white type, one hot pink for action and accent.
  black: "#000000",
  white: "#FFFFFF",
  charcoal: "#141414",
  graphite: "#262626",
  gray: "#737373",
  silver: "#A3A3A3",
  pink: "#FF3EA5",
  "pink-soft": "#FF7AC2",
  // Status colours, tuned for AA on black.
  green: "#00B23B",
  red: "#FF6B7D",
  // Storefront: white and ink with a bright orange. Blaze is 3.7:1 on white, so there it is
  // for fills and large display type only; blaze-deep carries small text, links and focus.
  blaze: "#F04A12",
  "blaze-deep": "#C2380A",
  ash: "#F4F4F4",
  concrete: "#D9D9D9",
  ink: "#0A0A0A",
  slate: "#595959",
  "green-deep": "#137A3A",
  "red-deep": "#C21E3A",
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

export const themeNames = ["ivory", "noir", "light"] as const;
export type ThemeName = (typeof themeNames)[number];

/**
 * Ivory is the default (applied on :root) and the admin's look: black and pink. The storefront
 * sets its own theme on <html>: light (white, ink and orange) unless the shopper switches to
 * noir (ink and orange).
 */
export const defaultTheme: ThemeName = "ivory";

/** The native `color-scheme` (form controls, scrollbars) each theme renders with. */
export const themeColorSchemes = {
  ivory: "dark",
  noir: "dark",
  light: "light",
} as const satisfies Record<ThemeName, "light" | "dark">;

const blackAndPink = {
  surface: "black",
  "surface-raised": "charcoal",
  field: "charcoal",
  fg: "white",
  "fg-muted": "silver",
  accent: "pink",
  link: "pink",
  "border-strong": "gray",
  "border-subtle": "graphite",
  focus: "pink",
  primary: "pink",
  "on-primary": "black",
  "primary-hover": "pink-soft",
  "on-primary-hover": "black",
  sale: "pink",
  "on-sale": "black",
  success: "green",
  error: "red",
} as const satisfies Record<SemanticRole, PaletteName>;

export const themes = {
  ivory: blackAndPink,
  noir: {
    ...blackAndPink,
    surface: "ink",
    accent: "blaze",
    link: "blaze",
    focus: "blaze",
    primary: "blaze",
    "on-primary": "ink",
    "primary-hover": "white",
    "on-primary-hover": "ink",
    sale: "blaze",
    "on-sale": "ink",
  },
  light: {
    surface: "white",
    "surface-raised": "ash",
    field: "white",
    fg: "ink",
    "fg-muted": "slate",
    accent: "blaze",
    link: "blaze-deep",
    "border-strong": "gray",
    "border-subtle": "concrete",
    focus: "blaze-deep",
    primary: "blaze",
    "on-primary": "ink",
    "primary-hover": "blaze-deep",
    "on-primary-hover": "white",
    sale: "blaze-deep",
    "on-sale": "white",
    success: "green-deep",
    error: "red-deep",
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
 * `accent` and `border-subtle` are decorative only and deliberately absent:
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
  /** Small labels and navigation: sentence case, untracked. */
  labelTracking: "0em",
} as const;

/**
 * Motion: quick, crisp interface transitions and long, decelerating scroll reveals.
 * Everything is disabled under `prefers-reduced-motion`.
 */
export const motion = {
  durationFastMs: 150,
  durationBaseMs: 300,
  durationSlowMs: 400,
  durationRevealMs: 1100,
  /** Standard ease for hover, colour and layout changes. */
  easeStandard: "cubic-bezier(0.4, 0, 0.2, 1)",
  /** Entering elements: starts fast, settles gently. */
  easeDecelerate: "cubic-bezier(0, 0, 0.2, 1)",
  /** Scroll reveals (ease-out cubic). */
  easeReveal: "cubic-bezier(0.215, 0.61, 0.355, 1)",
} as const;
