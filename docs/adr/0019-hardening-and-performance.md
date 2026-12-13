# 0019 — Hardening and performance: CSP, real status codes, one error contract, edge, budget

**Context.** CP-11 hardens what CP-0 to CP-10 built. The brief asks for:

- nonce-based CSP and security headers;
- a Cloudflare configuration guide (WAF, cache rules, Access, Authenticated Origin Pulls);
- Docker hardening, Lighthouse runs, bundle analysis and a k6 load test.

Earlier checkpoints also left four items here:

- soft 404s and client-side redirects on uncached URLs (CP-5, CP-6);
- the upload outage while ClamAV starts (CP-6);
- the API documentation drift found by Schemathesis (CP-9);
- the ZAP gate decision (CP-9).

## Decisions

### Content Security Policy

- **Admin: per-request nonce.** The proxy creates a 128-bit nonce for every request. It sets
  the policy on both the request (Next reads the nonce from it and stamps its own scripts) and
  the response. Policy:

  ```
  script-src 'self' 'nonce-…' 'strict-dynamic' https://challenges.cloudflare.com
  style-src 'self' 'nonce-…'
  ```

  The root layout awaits `connection()`, so no admin page is prerendered with a stale nonce.

- **Storefront: strict policy without a nonce.** This is a deviation from the brief, chosen by
  the owner. Next's documentation states that nonces and Partial Prerendering exclude each
  other: a prerendered shell is shared by everyone, so it can't carry a per-request nonce.
  Keeping PPR (ADR 0012) means:

  - `script-src 'self' 'unsafe-inline'` plus the allowed third-party origins. Next writes page
    data as inline scripts.
  - Every script Next emits carries a SHA-256 `integrity` hash (`experimental.sri`), so a
    tampered file from the CDN or the origin is refused.
  - Every other directive is locked down: `default-src 'self'`, `object-src 'none'`,
    `base-uri 'none'`, `form-action 'self'`, `frame-ancestors 'none'`, `img-src` and
    `connect-src` limited to the media and upload hosts, and `upgrade-insecure-requests` over
    https.
  - What `'unsafe-inline'` gives up: an injected inline script would run. That needs an HTML
    injection first. React escapes everything it renders, and stored rich text (journal,
    pages) is rendered from a node tree, never as raw HTML (ADR 0017).

- **Third parties are per page.** Turnstile (`challenges.cloudflare.com`) is allowed for
  scripts and frames everywhere. Razorpay's script, frame, connect and image origins are
  allowed only on `/checkout` and `/orders/<id>`.
- **Origins come from the environment.** The proxies take origins from
  `MEDIA_PUBLIC_BASE_URL` and `S3_PRESIGN_ENDPOINT_URL`, validated at boot (https required when
  deployed). Nothing is hard-coded per environment.
- **Non-page responses get a deny-all policy.** Robots, sitemaps, health and webhooks send
  `default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`.

### Real status codes on the first request

PPR streams the shell (status 200) before a page can learn that its slug is unknown or has
moved. Before CP-11, a bad uncached URL got a 200 "not found" page or a client-side redirect.

- **Catalog, editorial and share URLs.** The storefront proxy now asks the API
  (`GET /catalog/resolve?path=`). The answer is `page`, `missing`, or `redirect` with its code.
  - Answers are cached in memory for 60 s, up to 5,000 entries.
  - Share links (`/designs/…`) are always asked fresh, because they can be revoked at any
    moment.
  - If the API doesn't answer within 1.5 s, the page renders as before (fail-open). A slow API
    must not take the shop down.
- **The site's own sections.** A path below `/account`, `/checkout`, `/orders` and the other
  own sections that matches no page used to fall through to the catalog's
  `[category]/[product]` route. These are now answered `missing` locally from a list of the
  app's pages, with no API call. A test keeps that list in step with `src/app`.
- **How a missing path becomes a 404.** It is rewritten to a path no route matches, so Next
  serves its prerendered not-found page with a real 404. (Next ignores a status set on a
  rewrite.) The response also gets `X-Robots-Tag: noindex`.
- **Checkout without a session.** A visitor with no session cookie (signed in or guest) has no
  bag, so the proxy sends `/checkout` to `/bag` with a 307. The page's own redirect could only
  happen after its shell had streamed.
- **Redirects.** Redirects are real 301/302/307/308 responses from the proxy, and they keep the
  query string unless the target sets its own. Trailing slashes are removed by the proxy
  (308), and every redirect has a `text/plain` body. This also fixes ZAP 10019.

### One error contract for the API

Every error now has the same body:

```
{ code, detail, errors?: [{ loc, msg, type }] }
```

That includes errors raised by the framework itself:

| Error                | Status | `code`               | Notes                                                                         |
| -------------------- | ------ | -------------------- | ----------------------------------------------------------------------------- |
| Validation failure   | 422    | `invalid_request`    | The field errors are listed.                                                  |
| Malformed body       | 400    | `malformed_request`  |                                                                               |
| Unknown route        | 404    | `not_found`          |                                                                               |
| Wrong method         | 405    | `method_not_allowed` | `Allow` lists the methods of the first route template that matches.           |
| Unexpected exception | 500    | `internal_error`     | Sent from the outermost middleware, so it still carries the security headers. |

- The OpenAPI document is post-processed so every 422 and 400 response points at this schema.
- UUID path parameters use Starlette's `:uuid` converter where a literal route shares the same
  prefix, so the right route is matched.
- Signed-link failures (email verification, password reset, invitations, newsletter, order
  links) now answer **404** `link_invalid` instead of 400. Razorpay signature failures now
  answer **401**.

### Text fields

`Trimmed` (`domain/text.py`) replaces `StringConstraints(strip_whitespace=True, …)` on 45
fields. Pydantic checked `max_length` after stripping, so a megabyte of spaces passed the
length check. `Trimmed` checks the raw length first, then strips and applies the minimum
length and the pattern. The OpenAPI schema states the same order.

### Containers and the edge

- **Tunnel.** Production publishes no ports. A `cloudflared` service (pinned by digest,
  read-only, non-root, no capabilities) shares a `tunnel` network with web and admin only. The
  Cloudflare guide is `docs/runbooks/cloudflare.md`. Authenticated Origin Pulls don't apply,
  because there is no public origin to protect.
- **Process limits.** Every service has a `pids` limit in `deploy.resources.limits`: 256, or
  512 for Postgres.
- **Read-only app code.** The Node images keep app files root-owned, so a compromised process
  can't rewrite its own code.
- **ClamAV before the API.** The API waits for ClamAV to be healthy, which removes the upload
  503 window after a start.

### Performance

- **One measurement.** First-load JS is the gzip (default level) total of every `<script src>`
  a modern browser loads (`infra/scripts/js-budget.sh`).
  - `noModule` polyfills are excluded, because browsers with module support never download
    them. Counting them explains the 182 KB figure reported at CP-9 and CP-10.
  - CI fails above **150 KB** on the shop's main pages.
- **Smaller bundles.** `@repo/ui` now declares `sideEffects: ["*.css"]`. `BannerLink` moved out
  of `banner.tsx`, so the root layout no longer pulls `next/image` onto pages without images.
  The Razorpay loader is imported on the first Pay press.
- **Load test.** `infra/k6/storefront.js`, with an image pinned by digest. It ramps to 50
  shoppers browsing, plus search at half the per-IP limit. It fails above 1% errors or the
  per-page p95 thresholds.

## Consequences

- The storefront CSP is weaker than a nonce policy against injected inline scripts. That is
  the cost of keeping prerendered pages. If PPR is ever dropped, switch the storefront to the
  admin's nonce policy.
- ZAP 10055 reports the storefront's `'unsafe-inline'`. How the gate treats it is the owner's
  decision (ADR 0006).
- Path answers can be up to 60 s stale. A product deleted a moment ago may still render its
  page, and that page then shows not-found as before.
- Adding a page under an own section without adding it to `OWN_PAGES` fails the unit test,
  never production.
