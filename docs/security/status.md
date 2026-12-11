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

## Open risks (owner checkpoint)

| Risk                                                                                                             | Mitigation                                    | CP      |
| ---------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | ------- |
| No CSP yet on web/admin                                                                                          | nonce-based CSP                               | CP-11   |
| `next/image` emits inline `style` attributes; a strict CSP needs `style-src-attr 'unsafe-inline'` or a loader    | decide with CSP design                        | CP-11   |
| First-load JS ~183 KB gz vs 120 KB budget; framework baseline alone is ~175 KB (CP-0)                            | measure/trim in CP-5, decide budget in CP-11  | CP-5/11 |
| No email verification or password reset yet (needs an email provider)                                            | verify-email + reset flows                    | CP-8    |
| New admins enrol TOTP on first sign-in (trust on first use)                                                      | one-time invitation/enrolment links           | CP-4    |
| Turnstile script must be allowed by the future CSP                                                               | add `challenges.cloudflare.com`               | CP-11   |
| Rotating `TOTP_ENCRYPTION_KEY` invalidates enrolled authenticators                                               | key-versioned re-encryption job               | CP-12   |
| Readiness endpoint reveals dependency status                                                                     | block `/health/*` at the edge                 | CP-11   |
| Dev ports bound on 127.0.0.1                                                                                     | prod override removes them; Cloudflare Tunnel | CP-11   |
| 500s raised by unhandled exceptions skip the API security-header middleware (Starlette's outer error middleware) | body is generic; edge adds headers            | CP-11   |
| ESLint 9 is end-of-life                                                                                          | track plugin support for ESLint 10            | each CP |
| Demo GST rates/HSN codes are illustrative; tax rules need confirmation with a tax adviser                        | admin-editable tax settings                   | CP-9    |
| `pg_trgm`/full-text search needs a superuser extension step on existing databases                                | add to init script + one-off ops step         | CP-5    |
| Product media and mockup images are not seeded (no media pipeline yet)                                           | R2 upload pipeline                            | CP-4    |
| Backups/restore not yet scripted                                                                                 | encrypted pg backups + restore drill          | CP-12   |
