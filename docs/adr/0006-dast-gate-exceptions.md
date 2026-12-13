# 0006 — ZAP baseline gate exceptions

ZAP rules ZAP rates WARN are escalated to **FAIL** (`.zap/web.conf`, `.zap/admin.conf`).
Explicit exceptions, all reported as INFO so they stay visible in every report:

| Rule                                    | App        | Why                                                                                                                                               | Since                 |
| --------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- |
| 90004 COEP                              | web        | `Cross-Origin-Embedder-Policy` would block the Razorpay checkout frame and script. CORP and COOP are set.                                         | CP-0                  |
| 10049, 10109                            | web, admin | Informational detections (cacheability, single-page-app detection), not vulnerabilities.                                                          | CP-0                  |
| 10111 Authentication request identified | web, admin | Detects that a sign-in form exists. Sign-in is protected by CSRF tokens, Turnstile, rate limits and lockout (ADR 0010).                           | CP-11, owner-approved |
| 10112 Session management response       | web, admin | Detects session cookies. The access and refresh cookies are `__Host-`, `HttpOnly`, `Secure`, `SameSite` (ADR 0010).                               | CP-11, owner-approved |
| 10031 User-controllable HTML attribute  | web, admin | Form values echoed back into inputs after a failed submit. React escapes every attribute value; the CSP is the second layer.                      | CP-11, owner-approved |
| 90003 Sub Resource Integrity missing    | web, admin | Flags `<link rel=preload>` for images and fonts, where SRI does not apply. Every script carries an `integrity` hash on the storefront (ADR 0019). | CP-11, owner-approved |

**Removed:** `10038 CSP header not set` was INFO until CP-11. Every response from both apps now
carries a CSP (ADR 0019), so 10038 is back to FAIL.

**10055 CSP (web only, CP-11, owner-approved).** ZAP reports the storefront's
`script-src 'unsafe-inline'`, the no-nonce policy chosen to keep prerendered pages (ADR 0019).
ZAP can only set a level per rule, so the whole rule is INFO on the storefront. Any other CSP
weakness there is caught by the policy's unit tests (`packages/auth/src/csp.test.ts`,
`apps/web/src/lib/csp.test.ts`). The rule stays FAIL on the admin.

The empty-body finding on redirects (10019 content-type missing) was fixed in code: every
redirect the proxies send carries `Content-Type: text/plain; charset=utf-8`.

The admin portal sends `COEP: credentialless`, `CORP: same-origin`, `COOP: same-origin`.
