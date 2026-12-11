# 0012 — Storefront catalog: rendering, caching, SEO and search

**Context.** CP-5 adds the storefront home, category, product and search pages, with full SEO
(metadata, JSON-LD, sitemaps, robots), ISR, filters and search. Builds run in CI and Docker with
no API reachable, so a build can never read the catalog. Admin edits must reach shoppers within
seconds. The Lighthouse targets are SEO, Accessibility and Best Practices 100, Performance ≥95.

**Decisions.**

- **Cache Components with tag revalidation.** `cacheComponents` is on. Every catalog read is a
  `"use cache"` function with the `catalog` cache-life profile (stale 5 min, revalidate 1 h,
  expire 1 day) and the same tags the API invalidates:
  - `catalog`, `catalog:nav`, `catalog:listings` (new: any visible product change);
  - `category:<id>` for the category, its subtree and its breadcrumbs;
  - `product:<id>` for the product and its related products;
  - `redirects`.

  The signed webhook (ADR 0011) expires them with `revalidateTag(tag, { expire: 0 })`. The time
  limits are only a backstop. A miss (unknown slug) is cached for minutes only, because a product
  published later has no tag on that entry yet.

- **Hermetic builds.** Product and category routes return one placeholder param (`_`, which is
  not a valid slug) from `generateStaticParams`. That gives each route a static shell without any
  API call.
  - Each real page renders on its first request and is then served from the cache until a tag
    expires: incremental static regeneration (ISR) without build-time data.
  - The header's category links, the home page's collections and the sitemaps read the catalog
    at request time (`connection()`), from the tagged cache.
- **Status codes come from the shell.** Existence, `notFound()` and `permanentRedirect()` run in
  the route shell, outside any Suspense boundary, with no segment `loading.tsx`. Once a path is
  cached, an unknown slug is a real 404 and a moved slug a real 308; Google treats 308 like 301.
  - The very first request for an uncached path is streamed instead. Unknown paths answer 200
    with `noindex`; moved paths answer with a client-side redirect. See the open risk in
    `docs/security/status.md`.
  - Redirect targets from the API are accepted only as same-site absolute paths (`localPath`),
    then sent absolute on `SITE_URL`.
- **Filters live in the URL.** The category listing is a plain GET form with no JavaScript:
  - `f=attribute:value`: OR within an attribute, AND across attributes;
  - `min` and `max` in whole rupees (paise for the API), compared against the "from" price;
  - `custom=1`, `sort` and `page`.

  Invalid values are dropped, not rejected. Only the listing reads `searchParams`; it streams
  inside its own Suspense boundary with a skeleton fallback. Facets and price bounds are counted
  over the whole category, before filters.

- **Refined views stay out of the index via a header.** Category metadata depends on the slug
  only, so it is rendered into the cached `<head>`. Metadata that reads `searchParams` would be
  streamed into the body, which Lighthouse and some crawlers miss. Any listing parameter (`f`,
  `min`, `max`, `custom`, `sort`, `page`) gets `X-Robots-Tag: noindex, follow` from the proxy,
  and every view keeps the category as its canonical. Search results are `noindex, follow`.
- **Structured data.**
  - Organization and WebSite (with SearchAction) on the home page, BreadcrumbList on category
    and product pages.
  - Product with an Offer, or an AggregateOffer for a price range, and an AggregateRating built
    from approved reviews. Ready-stock products are `InStock`; made-to-order products state no
    availability rather than a misleading one.
  - JSON-LD is rendered as a text child of `<script>` with `<` escaped, so there is no
    `dangerouslySetInnerHTML`.
  - FAQPage waits for an FAQ data source (CP-9).
- **Rich text is a typed node tree, not HTML.** The API parses Markdown (raw HTML off) into
  `RichNode`s with a closed set of node types. Links are limited to `https:`, `mailto:` and
  same-site paths, images become their alt text, and headings are clamped to h2–h4. The
  storefront maps each node type to an element, so no HTML string ever reaches the page. `nh3`
  was removed.
- **Search.**
  - A generated `products.search_vector`: English tsvector, weighted name A, subtitle B,
    description C, with a GIN index.
  - A trigram GIN index on `name` for typos.
  - Queries use `websearch_to_tsquery`, plus similarity ≥ 0.3.
  - `pg_trgm` lives in a dedicated `extensions` schema created by the superuser init script; the
    `public` schema stays function-free. The migration only checks that the extension exists.
  - Search is not cached in Next. It goes out with the shopper's IP, so the API's per-shopper
    limit (60/min) applies.
- **Storefront render budget.** Cache fills from the web container (`STOREFRONT_IPS`, no
  forwarded shopper IP) get their own limit (12,000/min). A burst of first renders after a
  deploy therefore doesn't exhaust the per-IP public read limit.
- **Sitemaps are route handlers.** `/sitemap.xml` is an index of `/sitemaps/pages.xml`,
  `/sitemaps/categories.xml` and `/sitemaps/products-N.xml` (5,000 per file, with image
  entries). We don't use `app/sitemap.ts` because the number of product files depends on the
  catalog, which builds never read.
- **Reserved category slugs.** A category may not use a first path segment that the storefront
  routes itself or will route: account, admin, api, cart, checkout, help, login, logout, og,
  orders, search, signup, sitemaps, styleguide, wishlist. Using one returns 422 `slug_reserved`.
- **Images.** `next/image` with responsive `sizes`, explicit width and height, `preload` only
  for the LCP image (the first product photo, or the first card in a grid), and lazy loading
  everywhere else. With `IMAGE_CDN=cloudflare`, a custom loader builds Cloudflare Image
  Transformations URLs: resizing and AVIF/WebP at the edge, never on the origin. Local stacks
  serve the uploads unresized.
- **Open Graph images.** Each product has a generated 1200×630 card (`opengraph-image.tsx`)
  with the name, category and price. The photo is the admin-chosen OG image, or else the first
  photo. It is fetched with a 3 s timeout and a 5 MB cap, embedded only if it is JPEG or PNG,
  and cached under the product tag. Otherwise the card is typographic.
- **Toasts only where used.** The toast provider moved from the root layout to the styleguide,
  the only page that uses it. That keeps it out of every storefront page's JavaScript.

**Measured (Docker stack, Lighthouse 13.7.0 mobile).**

| Page     | Performance | Accessibility | Best Practices | SEO |
| -------- | ----------- | ------------- | -------------- | --- |
| Home     | 100         | 100           | 100            | 100 |
| Category | 100         | 100           | 100            | 100 |
| Product  | 98–100      | 100           | 100            | 100 |
| Search   | 100         | 100           | 100            | 66  |

Search scores 66 for SEO because it is `noindex` on purpose.

First-load JS is 143.8 KB gzipped. Of that, 142 KB is Next 16.5 and React 19.3 runtime: React
DOM 70 KB, router 47 KB, error and not-found boundaries 21 KB, Turbopack 4.5 KB. App code is
1.8 KB. The 38.7 KB polyfill chunk is `noModule`, so modern browsers don't load it.

**Consequences.**

- An admin edit is live within seconds of the commit (verified in the stack: database change →
  API cache drop → worker webhook → page shows the new name in under 3 s).
- The 120 KB budget in the brief is below the framework's own floor. It needs an owner decision
  (see the open risks).
- The first request for an uncached unknown or moved URL is a soft 404 or a client-side redirect.
  Every later request gets the real status.
