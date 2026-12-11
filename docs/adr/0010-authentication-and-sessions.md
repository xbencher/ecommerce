# 0010 — Authentication, sessions and access control

**Context.** CP-3 adds customer and admin sign-in. The brief asks for Argon2id, secure cookies,
refresh rotation with reuse detection, CSRF protection, TOTP for admins, a permission dependency,
audit logging, rate limits and Turnstile. Several details were left open; each choice below takes
the more secure option, then the faster one.

**Decisions.**

- **Backend-for-frontend (BFF).** Browsers only ever talk to their own Next.js origin. Next holds
  the tokens in `httpOnly`, `SameSite=Lax` cookies and calls the API server-to-server with
  `Authorization: Bearer`. No token is ever readable by JavaScript, the API never sets cookies,
  and CORS stays closed. Over HTTPS every cookie uses the `__Host-` prefix (Secure, `Path=/`, no
  `Domain`); names carry the realm (`c_`/`a_`) because cookies ignore ports and both apps share
  `localhost` in development.
- **Opaque tokens, not JWTs.** Access tokens (10 minutes) live in Redis as
  `sha256(token) -> claims`; logout and revocation are immediate, with no signing keys to manage.
  Refresh tokens are one Postgres `sessions` row each (only the SHA-256 is stored), rotated on
  every use. Tokens carry a type prefix (`cat_`, `crt_`, `cpt_`) so secret scanners and log
  scrubbers recognise them and one kind can never be used as another.
- **Reuse detection.** Rotations of one sign-in share a `family_id`. A rotated refresh token
  presented again after a **10 s grace window** revokes the whole family and is audited as
  `auth.session.reuse_detected`. Within the window, a duplicate (two tabs refreshing at once) gets
  the _same_ successor pair from a Redis entry encrypted under a key derived from the presented
  token, so only its holder can read it. A family revocation also writes a Redis marker that
  outlives any access token, so outstanding access tokens die at once.
- **Lifetimes.** Customers: 30-day sliding refresh. Admins: 12 hours from sign-in, never extended.
- **Realms.** `sessions.realm` is `customer` or `admin`. Customer and staff accounts are separate
  populations: a customer cannot sign in to the admin, a staff account cannot sign in to the
  storefront, and tokens from one realm are rejected by the other.
- **Passwords.** Argon2id (RFC 9106 low-memory profile: t=3, m=64 MiB, p=4) in a thread pool
  bounded to 4 concurrent hashes per process, so a login flood queues instead of exhausting
  memory. NIST 800-63B policy: 12–128 characters after NFKC normalisation, no composition rules,
  not the account's email, and not in Have I Been Pwned (k-anonymity range API with padding).
  The breach check **fails open** (logged): a third-party outage must not stop sign-ups.
  Hashes are upgraded transparently on sign-in when parameters change.
- **Enumeration resistance.** Unknown email, wrong password, locked and disabled accounts all get
  the same `invalid_credentials` answer, and unknown emails still cost one Argon2 verification.
  Signup always answers `202 accepted`; an existing account is left untouched.
- **Lockout.** `failed_login_count` is incremented atomically; from the 5th consecutive failure
  the account locks for 30 s, doubling per further failure up to 1 hour. Locks are logged as
  `security.account_locked`.
- **Rate limits.** A Redis fixed-window Lua script (one atomic round trip) per IP and per email for
  login, per IP for signup and refresh, per user for TOTP and password changes. Identifiers are
  hashed so emails and IPs never appear in Redis keys. Over the limit: `429` + `Retry-After`.
- **Turnstile.** Verified server-side on sign-in and sign-up with the end user's IP and a per-form
  `action`, so a token solved on one form is useless on another. **Fails closed.** Cloudflare's
  test keys are refused outside local environments (API and both Next apps).
- **TOTP.** RFC 6238 via `pyotp`, 160-bit secrets, ±1 step of drift. Each accepted time step is
  claimed in Redis with `SET NX`, so a code works once. Secrets are encrypted with AES-256-GCM
  (`TOTP_ENCRYPTION_KEY`), with the user id as associated data so a ciphertext cannot be moved to
  another account. **Admins must use TOTP**: the first sign-in after a password check goes
  through enrolment before any session exists. Customers may opt in. A half-finished sign-in is
  a Redis "pending" token: 5 minutes, 5 code attempts, consumed atomically.
- **CSRF.** Server Actions already reject cross-origin posts (Origin vs Host). On top, every form
  carries a synchronizer token compared in constant time with an `httpOnly` cookie that the proxy
  issues on first visit. `SameSite=Lax` covers the remaining cross-site cases.
- **Token refresh in `proxy.ts`** (Next 16). When the access cookie has lapsed (it expires 30 s
  before the token) and a refresh cookie exists, the proxy rotates the pair and writes the new
  cookies to both the response and the forwarded request, so the page rendered by that request
  is already signed in.
- **Client IP.** The BFF forwards the end user's IP (Cloudflare's `CF-Connecting-IP`, falling back
  to the first `X-Forwarded-For` hop) as `X-Forwarded-For`. uvicorn trusts that header only from
  the two BFF containers, which have fixed addresses on the `edge` network
  (`FORWARDED_ALLOW_IPS=172.31.250.10,172.31.250.11`). The API is never routed to the internet
  directly; CP-11 must keep it that way or widen this list deliberately.
- **Authorisation.** `require_permission("orders:refund:approve", ...)` is a FastAPI dependency
  factory; unknown keys fail at import time. A user's permissions are the union of their roles,
  cached in Redis for 60 s (`invalidate_permissions` for immediate effect). Denials are logged.
  `ADMIN_IP_ALLOWLIST` optionally restricts the whole admin API, sign-in included.
- **Audit.** Auth events are written to `audit_logs` in the same transaction as the change they
  describe, with IP, user agent and request id, and no PII in the payload. Every admin mutation
  will call the auditor explicitly in its service (rather than a generic middleware) so the record
  carries before/after state and commits atomically with the change.
- **Bootstrap.** `python -m commerce_api.auth.bootstrap --email … --name …` creates a Super Admin;
  the password is prompted for without echo (or read from stdin), never passed as an argument.
- **API client typing.** The TypeScript client is generated without `--immutable`: openapi-fetch's
  `Readable<T>` only maps mutable arrays, so readonly arrays were mangled into unusable types.

**Consequences.**

- Email verification and password reset need an email provider; they arrive with CP-8, and the
  `password_changed_at` column will invalidate reset links issued before a change.
- Admin invitations (CP-4) should replace trust-on-first-use TOTP enrolment for new staff with a
  one-time enrolment link.
- The Turnstile script origin must be allowed by the CSP in CP-11.
- Rotating `TOTP_ENCRYPTION_KEY` invalidates enrolled authenticators until a re-encryption job
  exists.
