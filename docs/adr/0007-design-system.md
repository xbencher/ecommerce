# 0007 — Design system (`@repo/ui`)

**Context.** CP-1 needs brand tokens, Ivory and Noir themes, accessible base components and a
verifiable WCAG 2.2 AA guarantee, shared by the storefront and admin portal, within a tight JS
budget and a future nonce-only CSP.

**Decisions.**

- **Tokens live in TypeScript** (`packages/ui/src/tokens.ts`). `tokens.css` is generated from it
  (`pnpm --filter @repo/ui gen:tokens`) and a test fails on drift. Tailwind v4 reads the generated
  `@theme`; Tailwind's default palette is removed (`--color-*: initial`), so a component cannot use
  an off-brand colour.
- **Semantic roles, not raw colours, in components** (`bg-surface`, `text-fg-muted`, `text-link`,
  `border-border-strong`, …). Ivory applies on `:root`; Noir applies to any `[data-theme="noir"]`
  subtree, so a page can mix both (e.g. a Noir hero). No theme toggle or persisted preference yet:
  that needs a cookie and would make static pages dynamic, so it waits for a product decision.
- **Contrast is a CI gate.** `contrastRequirements` lists every allowed foreground/background
  pairing (24 per theme); the test checks each in each theme against AA (4.5:1 text, 3:1 UI).
- **Colour findings** from computing the brand palette:
  - Champagne `#C6A15B` is 2.2:1 on ivory: decorative only on light surfaces. Accent text and focus
    rings on light use champagne-deep (5.6:1).
  - Mist `#E8E2D9` is 1.2:1 on ivory: decorative dividers only. Control borders use taupe (3.7:1).
  - Brand success/error fail on onyx (2.6:1 / 2.2:1). Noir uses two added tints, `success-light`
    `#7FB98D` (8.6:1) and `error-light` `#D98C8C` (7.6:1).
  - Noir primary buttons are champagne with onyx text (8.1:1); hover inverts to ivory, because
    bordeaux is only 1.55:1 against onyx and the button would vanish.
- **Platform primitives over libraries.** Dialog/Drawer use native `<dialog>` + `showModal()`
  (focus trap, inert page, Escape, focus return; CSS-only enter/exit with `@starting-style`).
  Select is a native `<select>`. Swatches are native radios in a `<fieldset>`. No headless UI
  dependency, and the interactive code is about 3 KB gzipped.
- **CSP-ready by construction.** No inline `style` attributes in our components: swatch colours
  are SVG `fill` attributes, chips likewise. `next/image` still emits `style` attributes; see the
  CP-11 note in `docs/security/status.md`.
- **Fonts** via `next/font/google`: Cormorant Garamond (400/500/600) and Inter (variable), Latin
  subset, `display: swap`, downloaded at build time and served from our origin (no runtime request
  to Google; works under `font-src 'self'`).
- **Client entry points are separate** (`@repo/ui/toast`, `@repo/ui/modal`) so pages only ship the
  interactive code they use. `@repo/ui` itself is server-safe.
- **`/styleguide`** is a static route on the storefront, `noindex, nofollow`, excluded from the
  sitemap (CP-5).

**Consequences.** Adding a colour means editing `tokens.ts`, regenerating, and adding any new
pairing to `contrastRequirements`; the test then proves it in both themes. Admin-defined swatch
colours are untrusted input and must pass `isHexColor()` before rendering.
