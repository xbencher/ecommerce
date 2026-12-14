# 0022 — Storefront look: street and ink themes, Anton capitals, outline artwork

**Context.** The owner chose a bold streetwear look for the whole storefront, from a reference
page: huge condensed capitals, a bright orange accent on white, black bands, a tilted strip of
running words and round dashed calls to action. The admin keeps its quiet ivory look. The
storefront has no product or lifestyle photography yet, and the reference's photos are not
ours to use.

## Decisions

### Two new themes in the design system

- `street` (light, the storefront default) and `ink` (dark, for bands inside it) join `ivory`
  and `noir` in `packages/ui/src/tokens.ts`. Each theme declares its colour scheme in
  `themeSchemes`, which the generated CSS uses.
- New palette entries: `blaze` (#F04A12), `blaze-deep`, `ash`, `graphite`, `steel`, `smoke`,
  `concrete`.
- A new role, `on-accent`, is the text on accent fills. The contrast gate now also checks
  `on-accent` on `accent` in every theme.
- Bright `blaze` is used for fills and large display text only: on white it reaches 3.7:1,
  which meets the large-text minimum (3:1) but not body text (4.5:1). Links, focus rings and
  sale badges on light surfaces use `blaze-deep` (5.4:1). On `ink`, `blaze` is used for text
  as well (5.3:1).
- Dark sections set `data-theme="ink"` rather than hard-coded colours, so every component
  inside them reads the right roles. Admin banners chosen as "noir" render as `ink` bands.

### Type

- Headings use Anton (SIL Open Font License, self-hosted by `next/font`, no third-party
  request, so the CSP is unchanged), set in capitals. Body text stays Inter.
- Capitals are applied with CSS, so accessible names and test selectors are unchanged.

### Photos and artwork

- Every photo spot reads images the admin already manages: category tiles use their
  collection's photos and the hero frames use the first three. Until a photo exists, an inline
  SVG outline of the product (scarf, muffler or bag) on a block of theme colour is shown. It
  is decorative, hidden from screen readers, costs no request and keeps the layout fixed, so
  nothing shifts when photos arrive.
- The figures in the black band are worked out from the live catalog (pieces, collections);
  nothing is invented.

### Motion and performance

- The strip scrolls with a CSS animation only for visitors who have not asked for reduced
  motion; screen readers hear its words once. No JavaScript was added: pages stay at
  138–148 KB of first-load JavaScript, under the 150 KB budget.

## Consequences

- One look for shoppers, one for staff; the admin and its contrast checks are untouched.
- Swapping the accent later means editing two palette entries; the contrast gate catches a
  colour that fails.
- Product cards without photos still show a plain grey panel until photos are uploaded.
