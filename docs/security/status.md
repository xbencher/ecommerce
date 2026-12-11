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

## Open risks (owner checkpoint)

| Risk                                                                                                             | Mitigation                                    | CP      |
| ---------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | ------- |
| No CSP yet on web/admin                                                                                          | nonce-based CSP                               | CP-11   |
| No auth, CSRF, rate limiting, Turnstile                                                                          | not exposed publicly yet                      | CP-3    |
| Readiness endpoint reveals dependency status                                                                     | block `/health/*` at the edge                 | CP-11   |
| Dev ports bound on 127.0.0.1                                                                                     | prod override removes them; Cloudflare Tunnel | CP-11   |
| 500s raised by unhandled exceptions skip the API security-header middleware (Starlette's outer error middleware) | body is generic; edge adds headers            | CP-11   |
| ESLint 9 is end-of-life                                                                                          | track plugin support for ESLint 10            | each CP |
| Backups/restore not yet scripted                                                                                 | encrypted pg backups + restore drill          | CP-12   |
