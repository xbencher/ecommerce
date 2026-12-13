# Security status

Updated each checkpoint. Target: OWASP ASVS L2, defense in depth. No system is "100% secure";
residual risks are listed explicitly.

## CP-0 — verified controls

- Strict TypeScript + typed lint (no `any`, `as`, `!`, ts-comments; inline disables rejected).
- `mypy --strict` (no explicit `Any`), ruff `ALL` incl. bandit (`S`).
- API: validation errors never echo input; unhandled errors return a generic 500; request IDs;
  `nosniff`, `frame-ancestors 'none'`, `no-store`, HSTS in staging/prod; CORS allowlist; docs
  hidden when deployed; logs JSON with PII/secret redaction.
- Containers: non-root, read-only, no capabilities, internal network without egress for data
  stores. DB/Redis least privilege (ADR 0005).
- Scans passing: pnpm audit, pip-audit, Semgrep, gitleaks, Trivy (images + config), ZAP baseline
  (with ADR 0006 exceptions), Schemathesis.

## CP-1 — verified controls

- WCAG 2.2 AA contrast gate: 24 token pairings × 2 themes, tested in CI (`@repo/ui`).
- No inline `style` attributes or `dangerouslySetInnerHTML` in design-system components; untrusted
  swatch colours must pass `isHexColor()` and render as SVG `fill`.
- Fonts self-hosted at build (no third-party runtime requests). Images: AVIF/WebP via `next/image`.
- Supply chain: `@types/node` moved inside the 7-day cooldown; attested `undici-types` (ADR 0008).

## CP-2 — verified controls

- Least privilege in practice: migrations run only in the one-shot `migrate` container as the
  schema owner; `commerce_app` has DML only, no `TRUNCATE`, no DDL, no access to
  `alembic_version` (integration-tested).
- Append-only audit log, stock ledger and order history: triggers block even the owner; the app
  role has no `UPDATE`/`DELETE` grant (integration-tested). Order items are immutable snapshots.
- Four-eyes refunds enforced by the database; money and stock can never go negative.
- Server-side prices only: carts store no prices; order totals must balance (`CHECK`).
- Customisation JSON is schema-validated (strict, `extra="forbid"`); text rules use fixed
  character sets (no admin-supplied regex). Redirect, banner and canonical URLs are restricted
  to same-site paths or `https://` by `CHECK` (no `javascript:`/`data:` open redirects).
- Secrets: only SHA-256 hashes of refresh and guest tokens are stored; TOTP secrets are
  encrypted at the application layer (key management in CP-3).
- Fixed a CP-0 logging bug: ISO timestamps were being masked as phone numbers.

## CP-3 — verified controls

- Argon2id (64 MiB, t=3, p=4) with bounded concurrency; NIST length policy; Have I Been Pwned
  k-anonymity check; transparent rehash. Unknown emails cost the same as wrong passwords.
- Opaque access tokens (10 min, Redis) and rotating refresh tokens (Postgres, SHA-256 only) with
  family-wide revocation on reuse, a 10 s concurrency grace, and immediate logout.
- Lockout with exponential backoff; Redis rate limits with `Retry-After`; Turnstile verified
  server-side, per-form action, fail-closed; test keys refused when deployed.
- Mandatory TOTP for admins (enrolment before any session), optional for customers; secrets
  AES-256-GCM encrypted and bound to the account; one-time codes (replay rejected).
- Tokens only in `httpOnly`, `SameSite=Lax`, `__Host-` cookies held by the Next.js BFF; CSRF
  synchronizer token on every Server Action on top of Next's Origin check.
- `require_permission()` on admin routes, permission cache with invalidation, optional admin IP
  allowlist; customer and admin realms strictly separated.
- Auth events in the append-only audit log, written in the same transaction as the change.
- Client IP trusted only from the BFF containers' fixed addresses.
- All flows covered by integration tests against live Postgres and Redis.

## CP-4 — verified controls

- Every catalog endpoint has Pydantic in/out models, a `require_permission` dependency
  (`categories:*`, `attributes:*`, `products:*`, `media:*`, `seo:manage`) and a rate-limit
  category. Price changes additionally need `pricing:update`. Every change is audited in the same
  transaction.
- Optimistic concurrency (`expected_updated_at`, 409) on every update.
- Image uploads:
  - the body is streamed with a 15 MB cap;
  - the format is identified from magic bytes;
  - images over 40 MP are refused before decoding;
  - every image is re-encoded, which strips metadata;
  - the server picks the storage key;
  - processing runs at most two at a time.
- Bucket:
  - only the API can write, and anonymous access is read-only;
  - anonymous PUT, LIST and DELETE and wrong keys were checked against SeaweedFS and refused.
- Markdown is rendered with raw HTML off, then cleaned by the nh3 allowlist (`https` and `mailto`
  links only, `rel="noopener noreferrer nofollow"`). Superseded in CP-5 by a typed node tree.
- Revalidation webhook:
  - HMAC-SHA256 over the timestamp and the body;
  - ±300 s window;
  - 16 KiB body cap;
  - strict tag schema;
  - one generic 401.

  It was smoke-tested in the stack: unsigned, wrong-secret and stale requests got 401, a valid
  request got 200, and an oversized one got 413.

- The secret is validated at server boot and is never needed at build time.
- Drafts, future scheduled products and products in hidden category branches never appear in
  public reads, because visibility is decided at read time.
- Slug changes and deletes leave 301 redirects, and chains are flattened.
- Admin catalog pages:
  - every route requires a session and a permission (no session → `/login`, missing permission
    → 403 page);
  - every Server Action checks CSRF and validates its input with Zod before calling the API.

## CP-5 — verified controls

- Rich text reaches the storefront as a typed node tree with a closed set of node types. No HTML
  string is ever rendered.
  - Links are limited to `https:`, `mailto:` and same-site paths (not `//` or `\`).
  - Tests cover script, event-handler, `javascript:`/`data:` and protocol-relative sources.
  - External links get `rel="noopener noreferrer nofollow"`.
- JSON-LD is a text child with `<` escaped. A test confirms that a `</script>` value cannot close
  the element. `dangerouslySetInnerHTML` stays banned by lint.
- Redirect targets from the API are accepted only as same-site absolute paths; `//host`, `/\host`
  and schemes are refused (unit-tested).
- Category slugs that would shadow storefront routes are refused (422 `slug_reserved`).
- Listing query parameters are validated on both sides:
  - the web drops invalid values;
  - the API's `ListingQuery` forbids unknown parameters and bounds every value (20 filters,
    page 1–500, prices ≥ 0);
  - filter codes are pattern-checked and bound as SQL parameters.
- Search:
  - per shopper IP limit of 60/min (the shopper IP is forwarded only for search);
  - query length 2–100;
  - at most 20 pages;
  - `websearch_to_tsquery`, so user syntax can't raise errors.
- `pg_trgm` is installed in a dedicated `extensions` schema (PUBLIC revoked; usage granted to the
  app and migrator), so `public` stays function-free (existing test).
- Cache fills from the storefront container get a separate rate-limit budget, keyed on the
  configured container IP with no forwarded shopper IP. Shopper traffic stays on per-IP limits.
- The OG photo fetch allows only http(s), refuses redirects, and has a 3 s timeout, a 5 MB cap and
  a JPEG/PNG allowlist. The URL comes from the API's media records, never from the request.
- Cached catalog reads carry no shopper data or cookies. Search, the only shopper-specific read,
  is never cached in Next.
- Stack smoke test:
  - pages return 200; unknown paths return 404 (cached) or 200 with `noindex` (first request);
  - moved paths return 308;
  - refined views carry `X-Robots-Tag: noindex, follow`;
  - sitemaps and robots are served, and an unknown sitemap name returns 404;
  - revalidation goes from database change to updated page in under 3 s.

## CP-6 — verified controls

- Customer uploads (integration-tested; the live scanner tests run in CI against the pinned ClamAV
  image):
  - The web route accepts only same-origin requests (`Sec-Fetch-Site`, `Origin` = `SITE_URL`)
    with a valid `X-CSRF-Token`. It applies an image content-type allowlist, caps the body at
    25 MB and times out after 60 s.
  - The API caps the stream at the template's limit (413 `image_too_large`) and checks magic
    bytes; SVG and other formats get 422.
  - ClamAV scans the raw bytes before any decode. EICAR is refused with a generic message; a
    scanner that is down, slow, or over its stream limit answers 503 and stores nothing (tested
    with a 31 MB stream against real clamd).
  - Images are decoded under pixel limits and re-encoded, so metadata and appended data are
    dropped.
  - Files are stored only in a private uploads bucket. Anonymous reads get 403 (smoke-tested);
    the browser uses presigned URLs that expire after 10 minutes. The API refuses to start if
    the uploads bucket equals the public media bucket.
  - Limits per owner: 50 uploads, 100 designs, 20 uploads per 10 minutes, plus a per-IP
    budget. A product with no image option refuses uploads (`uploads_not_accepted`).
- Ownership (integration-tested):
  - Guests hold a 256-bit token in an httpOnly cookie (`__Host-` over HTTPS); the API stores only
    its hash.
  - Missing, malformed or forged credentials get 401. Another owner's upload or design gets 404
    on read, update and delete.
  - A design that references someone else's upload is refused (`design_invalid`).
  - Sign-in claims guest work, and the cookie is deleted only when the claim succeeds.
- Pricing: totals, lead times and dates come only from the API in integer paise. Specs are
  checked against the live template, and saved designs are re-quoted on load. Custom text is
  NFC-normalised, checked for length, line count, character set and palette, and passed through
  the abuse filter (whole words, after leetspeak and spacing tricks).
- Share links: 256-bit random tokens. Sharing again issues a new token; unsharing or deleting the
  design revokes it. Shared pages carry `noindex, nofollow` and a `no-referrer` policy.
- Redirect after sign-in (`next`): only same-site paths outside `/account/login` are accepted
  (unit-tested), and the default is `/account`.
- Browser-side readers for `sessionStorage` and upload answers build fresh objects, drop unknown
  keys, refuse `__proto__` keys and accept only `http(s)` preview URLs (unit-tested). The API
  re-validates everything.
- ClamAV container: digest-pinned, uid 1000, read-only root, configuration on tmpfs, private
  `scan` network shared only with the API, 2 GB memory limit.
- Admin builder: every route needs `customization:read`/`customization:manage`; prices also need
  `pricing:update` (integration-tested with custom roles). Mockups and swatches go through
  the catalog media pipeline (ADR 0011).
- Customizer page: first-load JS 144.4 KB gzipped (budget 150 KB). Lighthouse 13.7.0 scores
  100/100/100/100 with CLS 0 and TBT 10–30 ms (three runs).

## CP-7 — verified controls

- Prices, discounts and stock never come from the browser (integration-tested). Every bag read
  re-prices from live data. Checkout re-prices inside the order transaction and refuses
  (`price_changed`) if the total differs from the one the shopper was shown.
- Checkout requires:
  - a valid Turnstile token (action `checkout`);
  - CSRF on every Server Action;
  - rate limits per owner and per IP;
  - an `Idempotency-Key`, stored hashed with the owner and unique per order. A replayed or doubled
    submit returns the same order (tested).
- Without payment keys, checkout answers 503 before writing anything (tested; also checked on
  the running stack: no order, no stock held).
- Stock holds take row locks in a fixed order and are recorded in the stock ledger; expiry
  gives them back (tested). The last use of a limited coupon cannot be taken twice (row lock plus
  redemption in the same transaction).
- Payments (integration-tested with a fake provider; client unit-tested over a mock
  transport):
  - The checkout callback signature is checked in constant time, and the payment is then read
    back from Razorpay. Only a captured payment of exactly the order's amount and currency marks
    it paid; a short payment is refused.
  - Webhooks need a valid HMAC over the raw body. Bad signatures get 400; bodies over 256 KB get 413.
  - Each event id is processed once (replays are acknowledged and ignored). `webhook_events` is
    append-only for the app role.
  - Payments for a cancelled order are recorded and audited for refund, never lost.
- Settings: Razorpay keys are all-or-none and required outside local environments; secrets must
  be at least 16 characters; production refuses test keys (unit-tested).
- Database guarantees (tested):
  - The GST split adds up to the tax and uses only one kind (CGST + SGST, or IGST).
  - The place of supply is a two-digit code.
  - A pending order has a payment deadline.
  - Order items are immutable, and held stock cannot exceed the quantity.
- Storefront:
  - The webhook relay forwards the raw body and only well-formed signature and event-id
    headers, with a 256 KB cap and a 10 s timeout. It is excluded from the session proxy.
  - Razorpay Checkout loads only when paying.
  - The `Cross-Origin-Opener-Policy` is relaxed to `same-origin-allow-popups` on `/checkout` and
    `/orders/:order` only.
- Lighthouse 13.7.0 (mobile):

  | Page     | Performance | Accessibility | Best Practices | CLS | Simulated LCP |
  | -------- | ----------- | ------------- | -------------- | --- | ------------- |
  | Checkout | 100         | 100           | 100            | 0   | —             |
  | Bag      | 94          | 100           | 100            | 0   | 3.0 s         |

  On the bag, the LCP element is the streamed delivery line. SEO is 63 on both pages because
  they are `noindex` by design.

- First-load JS: 149.9 KB gz on checkout and 148.5 KB on the bag, within the 150 KB budget.

## CP-8 — verified controls

- Order moves go through one table-driven state machine (unit-tested for every pair of states).
  - Each staff move checks its own permission on top of the route's.
  - A stale `expected_status` gets 409 and changes nothing.
  - Cancelling, reworking and returns need a note.
  - Every move is written to the status history and the audit log.
- Design review (integration-tested):
  - The customer decides on a named proof revision; an older revision is refused.
  - Empty change requests are refused.
  - Proofs are drawn on the server from the specification frozen at placement, never from data
    the browser sends.
  - Review events are append-only for the app role.
- The print-ready ZIP is served only by a signed link a few minutes long, after an
  `orders:export` check, and each download is audited.
- Customer order access:
  - The owner (session or guest token), or an HMAC-signed 30-day link (`ORDER_LINK_SECRET`, at
    least 32 characters, compared in constant time).
  - The link lives in an httpOnly cookie scoped to that one order's path.
  - Bad, expired or foreign tokens get the same 404 as a missing order (tested).
  - Link exchange is limited per IP.
- Invoices:
  - Numbers come from a locked per-financial-year counter: no gaps, no duplicates.
  - The seller's details are copied onto the invoice, and invoice rows are append-only.
  - The GSTIN check digit is verified.
  - Every invoice outside production carries a specimen watermark.
  - PDFs are served `no-store`, behind order access or `orders:invoice`.
- Refunds:
  - Four-eyes: the approver must differ from the requester, enforced in code (403) and by a
    database check.
  - The amount can never exceed what is still refundable (422).
  - A provider retry first reads back that payment's refunds and matches them by our refund id,
    so a lost reply never refunds twice (tested with the fake provider).
- Account links (verify email, reset password):
  - A 256-bit single-use token, minted only when its email is sent; only the SHA-256 hash is
    stored.
  - Verify links last 48 hours and reset links 1 hour. The token travels in the URL fragment,
    so it stays out of logs and referrers.
  - Verification needs a button press, so a mail scanner opening the link does not confirm it.
  - A reset spends every outstanding reset link, revokes every session and clears the lockout.
  - Recovery and signup answer the same whether or not the account exists, with limits per IP
    and per address (tested).
- Email outbox:
  - Each email is written in the same transaction as its event, and the dedupe keys make retries
    send once.
  - HTML templates are autoescaped.
  - Failed sends retry with bounded backoff.
  - Sent and failed rows are purged after 30 and 90 days, because they hold personal data.
  - Outside local environments the worker refuses unencrypted or unauthenticated SMTP and
    non-https link bases (unit-tested).
- Stock: every change goes to the ledger with its actor. Adjustments can never push stock below
  what is held for open orders (422).
- Mailpit (local only) runs hardened (non-root, read-only, no capabilities) on an isolated
  `mail` network, with its UI on 127.0.0.1. The production compose file disables it.

- Lighthouse 13.7.0 (mobile), account pages opened from an emailed link:

  | Page            | Performance | Accessibility | Best Practices | CLS | Simulated LCP |
  | --------------- | ----------- | ------------- | -------------- | --- | ------------- |
  | Verify email    | 100         | 100           | 100            | 0   | 0.9 s         |
  | Reset password  | 100         | 100           | 100            | 0   | 0.9–1.0 s     |
  | Forgot password | 100         | 100           | 100            | 0   | 0.9 s         |
  | Link expired    | 100         | 100           | 100            | 0   | 1.0 s         |

  SEO is 63 on these pages because they are `noindex` by design. Reset password scored 96 on
  one of three runs (simulated LCP 2.7 s; observed 0.48 s).

- First-load JS (gz): account pages 146.9–147.3 KB; order page about 148.7 KB (from the route's
  build manifest, since a live order needs payment keys). All within the 150 KB budget.

## CP-9 — verified controls

- Staff join by invitation only (integration-tested):
  - The link is a single-use, hashed token valid for 72 hours, carried in the URL fragment.
  - Accepting sets the password (strength and breach checks) and enrols TOTP in one step.
  - A resent or reset invitation spends every older link. Accepting is limited per IP.
- Role and staff guards are enforced in the API, not the screens (integration-tested):
  - Nobody can grant a permission they do not hold.
  - Nobody can change their own access.
  - The store always keeps an active Super Admin with a second factor.
  - System roles cannot be deleted.
  - When someone's access shrinks, their sessions end at once.
- Settings:
  - Each section is validated by the model its readers use.
  - Saves are versioned (a stale editor gets 409) and audited with the values before and
    after.
  - The legal entity needs `taxes:manage`, and its GSTIN check digit is verified.
  - Payment keys are not editable in the admin.
- Customers: blocking ends every storefront session and refuses sign-in. Notes, edits and
  blocks are audited.
- Newsletter (integration-tested):
  - Double opt-in, with ticked consent and Turnstile.
  - Rate limits per IP and per address.
  - The same answer whether or not an address is subscribed.
  - Confirm and unsubscribe links are HMAC-signed with separate purpose labels and act only
    when a button is pressed.
  - Exports are capped at 50,000 rows and audited.
- Content: CMS, journal and FAQ bodies are Markdown, served as typed nodes. The admin cannot
  put HTML into a storefront page. Redirect loops, self-redirects and chains are refused.
- Email previews render in a sandboxed `iframe` (`sandbox=""`, no scripts, no same-origin).
- Audit log: keyset pages only; exports are capped and are themselves audited.
- Admin CSV exports are fetched by the signed-in admin's session and served
  `private, no-store`.
- NUL characters are refused at the API edge (`text_guard.py`): a JSON body with `\u0000`, or a
  URL with `%00`, gets 422 before routing. Found by Schemathesis as a 500 on newsletter signup;
  the same input would have failed in any text field. Emails with control characters are refused.
- Scans: pnpm audit, pip-audit, Semgrep, gitleaks (history and changed files) and Trivy (images
  and config) pass. ZAP and Schemathesis findings are in the risk table below.

## CP-10 — verified controls

- Account routes need a signed-in customer and are limited per account (reads 300/min, writes
  60/min, reviews 20/hour). Another customer's address or review is a 404 (integration-tested).
- Saved addresses are validated by the checkout's address model. Address changes are audited
  without the address itself.
- Reviews (integration-tested):
  - only after delivery, once per piece;
  - abuse-filtered before storing;
  - public only after a moderator approves (`reviews:moderate`);
  - edits go back to moderation, and stale decisions get 409;
  - the public list shows first name and last initial only.
- The product page wishlist button and checkout prefill are per visitor and never cached.

## CP-11 — verified controls

- **CSP on every response.**
  - Admin: per-request nonce with `'strict-dynamic'`; the nonce was checked to match across
    all 14 scripts on a page.
  - Storefront: strict policy, scripts with SHA-256 integrity, and third parties per page
    (Razorpay on checkout and order pages only).
  - Non-page responses: deny-all.
  - Unit-tested in `packages/auth/src/csp.test.ts` and both apps' `lib/csp.test.ts`.
- **Real status codes.** Unknown catalog, editorial, share and own-section paths answer 404 on
  the first request. Moved paths answer 301/308 with the query string kept. Trailing slashes
  are removed with a 308. Every redirect body is `text/plain`. Verified against the running
  stack.
- **One API error contract** (`{code, detail, errors?}`) for framework errors too: 400, 404,
  405 with `Allow`, 422 and 500. A 500 carries the security headers. Schemathesis
  (`--checks all`): 237 operations, 22,115 cases, no failures.
- **Length checks.** Text length is checked before whitespace is stripped (`Trimmed`, 45
  fields).
- **Signed-link and webhook failures.** Bad links answer 404 `link_invalid`; a bad Razorpay
  signature answers 401.
- **Containers.**
  - Production publishes no ports. The `cloudflared` connector is pinned, read-only,
    non-root, with no capabilities, and on the `tunnel` network with web and admin only.
  - Every service has a pids limit.
  - The Node images' app code is root-owned.
  - The API starts only after ClamAV is healthy.
- **ZAP baseline.** Admin: 0 FAIL, 64 PASS. Web: 0 FAIL (10055 `'unsafe-inline'` is INFO, owner-approved).
  The gate is unchanged except the owner-approved INFO rules in ADR 0006.
- **Performance.**
  - First-load JS: 138–148 KB gzipped on the shop's main pages, gated in CI at 150 KB.
  - k6 with 50 concurrent shoppers: 0% errors, p95 52 ms (local).

## CP-12a — verified controls

- **Gift cards.**
  - Codes are stored only as SHA-256 plus the last four characters; the full code is shown
    once.
  - The ledger is append-only for the application role.
  - Restores need a second person; the database enforces it.
  - Redemption is rate-limited per shopper and per IP.
  - The amount due is re-checked at checkout.
- **Campaigns.**
  - Plain text only, through the autoescaped template.
  - Each email is re-checked when it goes out (suppression, subscription, campaign state).
  - RFC 8058 one-click unsubscribe; hard bounces are suppressed.
  - Transactional email is sent first.
- **Retention.** Database-first sweeps for unsaved uploads (30 days), print bundles (180 days
  after close) and proofs (3 years), plus a two-day-grace orphan sweep of known prefixes.
  Purged files are never redrawn, and a download answers 410. A test fails if a key column is
  missing from the sweep's registry.
- **Rotation.** TOTP keys rotate without locking anyone out: a previous-key window, resealing
  at sign-in, and a batch command. The storefront accepts the previous revalidation secret
  during a rotation and checks every secret.
- **Alerting.** Signals are counted per minute in Redis, and the worker checks them every
  minute. `GET /health/alerts` requires a bearer token (404 when none is set) and answers 503
  on a firing alert or a silent worker.
- **Share cards.** WebP photos get a Pillow-made JPEG copy at upload; older photos are
  backfilled.
- **Email queue (found by the new `email_backlog` alert).** One address that a mail header
  cannot carry (left by fuzzing) made every send run crash, so nothing behind it went out.
  - Such a recipient now fails alone (`bad_recipient`).
  - Every email address the API accepts now refuses the RFC 5322 specials
    (`< > ( ) [ ] \ , ; : "`).
  - Verified on the local stack: 17 bad rows set aside, the waiting email sent, and the alert
    resolved.

## CP-12b — verified controls

- **Browser journeys** (`e2e/`, Playwright, Chromium): an admin is bootstrapped, sets up an
  authenticator and issues a gift card; a shopper personalises the bandana, pays with the
  card and the admin finds the order in design review. Real stack only; also a CI job. Three
  consecutive local runs passed.
- **Coverage:** 88% with branch coverage (floor 85%, enforced in CI).
- **Backups:** database dump, bucket archive and checksums; files private and git-ignored;
  an archive member outside `media/` or `uploads/`, or with an escaping key, is refused.
- **Restore drill:** into throwaway containers with no access to the live store; every table
  and every object compared. Passed on 13 Dec 2026.
- **Alerts:** a host heartbeat replaces polling from outside, which the topology never
  allowed; the heartbeat URL never appears on a command line.
- **Releases:** expand-then-contract migrations, so rollback is an image rollback; backup
  before every deploy.

## Open risks (owner checkpoint)

| Risk                                                                                                                                                                                                                                                                                                                           | Mitigation                                                                                                                                                       | CP      |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| No CSP yet on web/admin                                                                                                                                                                                                                                                                                                        | resolved: admin nonce CSP; storefront strict CSP without nonce (ADR 0019)                                                                                        | CP-11   |
| `next/image` emits inline `style` attributes; a strict CSP needs `style-src-attr 'unsafe-inline'` or a loader                                                                                                                                                                                                                  | resolved: `style-src-attr 'unsafe-inline'` only; style attributes cannot run script (ADR 0019)                                                                   | CP-11   |
| First-load JS 143.8 KB gz vs 120 KB budget: Next 16.5 + React 19.3 runtime is 142 KB, app code 1.8 KB (CP-5)                                                                                                                                                                                                                   | resolved: 150 KB budget (owner, CP-5); CI gate, one method; pages 138–148 KB (ADR 0019)                                                                          | CP-11   |
| First request for an _uncached_ unknown/moved URL streams: 200 + `noindex`, or a client-side redirect (cached: real 404/308)                                                                                                                                                                                                   | resolved: proxy asks `/catalog/resolve` first; real 404/301/308 (ADR 0019)                                                                                       | CP-11   |
| Redirects of a moved category drop the query string (filters)                                                                                                                                                                                                                                                                  | resolved: proxy redirects keep the query string (ADR 0019)                                                                                                       | CP-11   |
| Colour swatches use an inline `style` (hex); counts toward the `style-src-attr` CSP decision                                                                                                                                                                                                                                   | resolved: `style-src-attr 'unsafe-inline'` (ADR 0019)                                                                                                            | CP-11   |
| OG cards embed only JPEG/PNG photos; WebP uploads give a typographic card                                                                                                                                                                                                                                                      | resolved: WebP photos get a JPEG share-card copy at upload; a worker job backfills older ones (ADR 0020)                                                         | CP-12   |
| Customer uploads nobody saved stay in the private bucket until removed                                                                                                                                                                                                                                                         | resolved: daily sweep removes uploads no saved design or order uses, after 30 days (ADR 0020)                                                                    | CP-12   |
| Text abuse list lives in code; changing it needs a deploy                                                                                                                                                                                                                                                                      | resolved: store additions in settings (ADR 0017)                                                                                                                 | CP-9    |
| Customizer preview is approximate; the atelier proof is not yet composited on the server                                                                                                                                                                                                                                       | resolved: server-drawn proof at order review (ADR 0016)                                                                                                          | CP-8    |
| Unknown/revoked share links answer 200 + not-found (`noindex, nofollow`) on every request, since the token check streams                                                                                                                                                                                                       | resolved: proxy asks fresh for every share link; real 404 (ADR 0019)                                                                                             | CP-11   |
| Uploads answer 503 while ClamAV loads signatures (~40 s after start) or if it is down                                                                                                                                                                                                                                          | resolved: start window via the ClamAV health gate (ADR 0019); an outage still answers 503 and now fires `scanner_down` (ADR 0020)                                | CP-12   |
| No email verification or password reset yet (needs an email provider)                                                                                                                                                                                                                                                          | resolved: verify-email + reset flows (ADR 0016)                                                                                                                  | CP-8    |
| New admins enrol TOTP on first sign-in (trust on first use)                                                                                                                                                                                                                                                                    | resolved: invitation links (ADR 0017)                                                                                                                            | CP-9    |
| Turnstile script must be allowed by the future CSP                                                                                                                                                                                                                                                                             | resolved: allowed on every page (ADR 0019)                                                                                                                       | CP-11   |
| Rotating `TOTP_ENCRYPTION_KEY` invalidates enrolled authenticators                                                                                                                                                                                                                                                             | resolved: previous-key window, re-encryption at sign-in and `rotate_totp` command (ADR 0020)                                                                     | CP-12   |
| Shipping is one flat domestic rate with a free-over threshold; delivery windows are a store setting                                                                                                                                                                                                                            | resolved: shipping zones by GST state, each with its own rate, threshold and delivery window (ADR 0020)                                                          | CP-12   |
| A payment that lands after its order was cancelled needs a manual refund                                                                                                                                                                                                                                                       | resolved: refunds in the order admin (ADR 0016)                                                                                                                  | CP-8    |
| Razorpay Checkout and Turnstile must be allowed by the future CSP on checkout/order pages                                                                                                                                                                                                                                      | resolved: Razorpay origins on checkout and order pages only (ADR 0019)                                                                                           | CP-11   |
| Store settings (GST state, shipping, gift wrap, payment window) are set by the seed                                                                                                                                                                                                                                            | resolved: admin settings screens (ADR 0017)                                                                                                                      | CP-9    |
| Unpaid orders hold stock for the payment window (30 min default)                                                                                                                                                                                                                                                               | bounded by checkout rate limits; tune window                                                                                                                     | —       |
| Shipping and gift wrap are taxed at the bag's highest GST rate                                                                                                                                                                                                                                                                 | owner: confirm with tax adviser                                                                                                                                  | —       |
| Semgrep registry rule `insecure-hash-algorithm-sha1` now flags the HIBP k-anonymity lookup (SHA-1 is required by that API)                                                                                                                                                                                                     | resolved: owner-approved, rule-scoped exception (ADR 0015)                                                                                                       | CP-7    |
| After "changes requested", the atelier cannot change the frozen spec; it can only message, redraw, or reject (then refund)                                                                                                                                                                                                     | by design; customer re-orders for a new design                                                                                                                   | —       |
| Order links are 30-day bearer tokens; anyone with the email can view that order and answer its proofs                                                                                                                                                                                                                          | scoped to one order; rotate `ORDER_LINK_SECRET` to revoke all                                                                                                    | —       |
| Production SMTP relay needs SPF, DKIM and DMARC on the sending domain                                                                                                                                                                                                                                                          | documented: SPF, DKIM, DMARC (p=none → reject) and a header check in runbooks/production-deploy.md; owner sets the DNS at launch                                 | owner   |
| GST e-invoicing (IRN) is not implemented                                                                                                                                                                                                                                                                                       | owner: confirm turnover threshold with tax adviser                                                                                                               | —       |
| Seller legal entity for invoices comes from the seed                                                                                                                                                                                                                                                                           | resolved: admin settings, `taxes:manage` (ADR 0017)                                                                                                              | CP-9    |
| Proofs and print bundles are kept indefinitely in the private bucket                                                                                                                                                                                                                                                           | resolved: print bundles removed 180 days after the order closes, proofs after 3 years; never redrawn (ADR 0020)                                                  | CP-12   |
| Carrier tracking is entered by hand                                                                                                                                                                                                                                                                                            | carrier integration                                                                                                                                              | —       |
| Future CSP must allow the signed private-bucket host for proof images                                                                                                                                                                                                                                                          | resolved: upload host from `S3_PRESIGN_ENDPOINT_URL` (ADR 0019)                                                                                                  | CP-11   |
| Semgrep `direct-use-of-jinja2` (a Flask audit rule) flags the email renderer, which autoescapes HTML and is tested; now excepted by rule id                                                                                                                                                                                    | resolved: owner-approved, rule-scoped exception (ADR 0015)                                                                                                       | CP-8    |
| Readiness endpoint reveals dependency status                                                                                                                                                                                                                                                                                   | resolved: API never routed to the internet; WAF blocks the apps' `/api/health` (runbooks/cloudflare.md)                                                          | CP-11   |
| Dev ports bound on 127.0.0.1                                                                                                                                                                                                                                                                                                   | resolved: production publishes no ports; Cloudflare Tunnel (ADR 0019)                                                                                            | CP-11   |
| 500s raised by unhandled exceptions skip the API security-header middleware (Starlette's outer error middleware)                                                                                                                                                                                                               | resolved: the outermost middleware answers 500 with the security headers (ADR 0019)                                                                              | CP-11   |
| ESLint 9 is end-of-life                                                                                                                                                                                                                                                                                                        | track plugin support for ESLint 10                                                                                                                               | each CP |
| Demo GST rates/HSN codes are illustrative; tax rules need confirmation with a tax adviser                                                                                                                                                                                                                                      | editable per product; owner: confirm with tax adviser                                                                                                            | —       |
| Media objects left unreferenced (a failed object delete, or a crash between commit and cleanup) are never removed                                                                                                                                                                                                              | resolved: daily orphan sweep of both buckets after 2 days; a test guards that every key column is registered (ADR 0020)                                          | CP-12   |
| A captured revalidation webhook can be replayed within 5 min (it only expires the same cache tags again)                                                                                                                                                                                                                       | acceptable; nonce cache if this changes                                                                                                                          | —       |
| SeaweedFS internal ports have no authentication (local/CI only, isolated `media` network)                                                                                                                                                                                                                                      | R2 in production; never deployed                                                                                                                                 | —       |
| Revalidation secret is shared by worker and web; rotation needs both restarted together                                                                                                                                                                                                                                        | resolved: storefront accepts `REVALIDATE_SECRET_PREVIOUS` during a rotation (ADR 0020)                                                                           | CP-12   |
| Gift cards are not built (owner-scoped to CP-12)                                                                                                                                                                                                                                                                               | resolved: gift cards as payment, append-only ledger, four-eyes restores (ADR 0020)                                                                               | CP-12   |
| Newsletter campaigns cannot be sent from the store; confirmed subscribers are exported as CSV                                                                                                                                                                                                                                  | resolved: plain-text campaigns sent from the store with one-click unsubscribe (ADR 0020)                                                                         | CP-12   |
| An exported subscriber list in an external tool can go stale against later unsubscribes                                                                                                                                                                                                                                        | mitigated: campaigns now send from the store, which re-checks each address at send time; a CSV export still goes stale                                           | CP-12   |
| `ORDER_LINK_SECRET` also signs newsletter links; rotating it revokes order, confirm and unsubscribe links together                                                                                                                                                                                                             | acceptable; documented in the runbook                                                                                                                            | —       |
| Losing the only Super Admin's authenticator needs the command-line bootstrap                                                                                                                                                                                                                                                   | by design: no web path grants the top role                                                                                                                       | —       |
| Dashboard conversion is bag-to-order, not visit-to-order (no analytics cookies)                                                                                                                                                                                                                                                | labelled on screen; revisit with consented analytics                                                                                                             | —       |
| Banner, collection and content changes reach the storefront through the revalidation webhook; if it fails, pages stay stale until the cache life (1 h) ends                                                                                                                                                                    | resolved: a failed revalidation fires `revalidation_failing` (ADR 0020); pages still correct themselves within 1 h                                               | CP-12   |
| ZAP baseline gate (every rule escalated to FAIL, ADR 0006) fails on detections present since CP-3–CP-6: 10111/10112 (login form, CSRF cookie found), 10031 (form values reflected; React escapes), 10019 (empty redirect/404 bodies), 90003 (SRI on image preloads, where SRI does not apply). No remote CI has run since CP-0 | resolved: 10111/10112/10031/90003 INFO (owner), 10019 fixed (ADR 0006); web 10055 → new row                                                                      | CP-11   |
| Schemathesis (not run since CP-0) reports contract drift across the API: framework 400/422 bodies are `{"detail": …}` while the schema documents `{code, detail}` for every error; some statuses (400, 401) and `Allow` headers are undocumented                                                                               | resolved: one error contract; 22,115 cases pass; CI flags set (ADR 0019)                                                                                         | CP-11   |
| Guest orders are not attached to an account later created with the same email                                                                                                                                                                                                                                                  | attach after email verification                                                                                                                                  | —       |
| The review rating bars use an inline `style` (width); counts toward the `style-src-attr` CSP decision                                                                                                                                                                                                                          | resolved: `style-src-attr 'unsafe-inline'` (ADR 0019)                                                                                                            | CP-11   |
| Product pages show only the ten most recent reviews                                                                                                                                                                                                                                                                            | paged review list if volume grows                                                                                                                                | —       |
| Storefront CSP allows `'unsafe-inline'` scripts (no nonce, to keep prerendered pages); an HTML injection could run script                                                                                                                                                                                                      | SRI on every script, React escaping, no raw HTML rendering; owner-accepted (ADR 0019)                                                                            | —       |
| ZAP 10055 reports the storefront's `'unsafe-inline'`; the web ZAP gate fails on it                                                                                                                                                                                                                                             | resolved: owner-approved INFO on web only; policy unit-tested (ADR 0006)                                                                                         | CP-11   |
| Path answers are cached for 60 s; if the API is slow (>1.5 s) the page renders and decides itself (soft 404 as before)                                                                                                                                                                                                         | bounded staleness; fail-open keeps the shop up                                                                                                                   | —       |
| Load test ran on one laptop against the local stack (50 shoppers, p95 52 ms)                                                                                                                                                                                                                                                   | release checklist runs k6 against staging before each deploy (runbooks/production-deploy.md); owner: first run on staging at production size                     | owner   |
| No alerting yet (worker webhook failures, scan failures, 5xx rates)                                                                                                                                                                                                                                                            | resolved: minute alert check, `alert.firing` logs and token-protected `GET /health/alerts` for an uptime monitor (ADR 0020)                                      | CP-12   |
| CI has not run on GitHub yet (no Actions runs visible on the repository)                                                                                                                                                                                                                                                       | confirm Actions are enabled; first run on the CP-11 push                                                                                                         | CP-11   |
| Backups/restore not yet scripted                                                                                                                                                                                                                                                                                               | resolved: `backup.sh` (pg_dump + bucket archive + checksums) and `restore-drill.sh` into throwaway containers; 62 tables, 29 objects identical (ADR 0021)        | CP-12   |
| A customer whose TOTP secret opens with neither key (lost key, edited row) has no self-service recovery                                                                                                                                                                                                                        | operator clears it after identity check (runbooks/operations.md)                                                                                                 | later   |
| Gift cards are treated as multi-purpose vouchers (GST at redemption, not issue)                                                                                                                                                                                                                                                | confirm with the tax adviser                                                                                                                                     | owner   |
| Alerts reach a person only if an uptime monitor polls `/health/alerts`                                                                                                                                                                                                                                                         | resolved: host heartbeat (`alert-heartbeat.sh`) pings an outside monitor only while nothing fires; a missed ping pages, including host or worker down (ADR 0021) | CP-12   |
| WebP photos uploaded before 12a show a typographic share card until the backfill job reaches them                                                                                                                                                                                                                              | job runs every 10 minutes, 10 photos per run                                                                                                                     | CP-12   |
| A restore loses orders placed since the last nightly backup (no continuous WAL archiving)                                                                                                                                                                                                                                      | nightly backups; the restore runbook finds lost orders in Razorpay and sent email; add WAL archiving (e.g. pgBackRest to R2) when volume justifies               | later   |
| Backup folders hold personal data in plain form until the operator encrypts them                                                                                                                                                                                                                                               | created private (umask 077), git-ignored; runbook requires `age` encryption before copying off the host and deleting the plain copy                              | owner   |
| Gift-card-paid checkout failed without a payment provider; the admin order page crashed on any discount or gift card (both found by the browser journeys)                                                                                                                                                                      | resolved: checkout prices the bag before needing a gateway; totals built by a tested helper with no negative amounts (ADR 0021)                                  | CP-12   |
