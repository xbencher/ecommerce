# 0015 — Scanner suppressions: one approved Semgrep exception, and the rule for any more

**Context.** CI runs Semgrep with the registry packs pinned in `.github/workflows/ci.yml`.
A rule update began flagging `hashlib.sha1` in `auth/breach.py` (CP-3) as an insecure hash
(`python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1`). That code checks a
new password against Have I Been Pwned's range API. The protocol requires SHA-1. Only the first 5
hex characters are sent, the hash is never stored, and it protects nothing. The call already sets
`usedforsecurity=False`. Password storage uses Argon2id (ADR 0010). The project rules forbid
suppression comments unless the owner approves.

**Decision.** The owner approved a first exception (2026-12-12): a `# nosemgrep: insecure-hash-algorithm-sha1` comment on the
first line of the call. It names only that one rule and gives its reason in a comment beside it.
Semgrep's other rules still apply to the line, and the rule still applies everywhere else.

**Policy for future exceptions.** Never disable a rule globally or exclude a path. Each new
suppression needs:

- the owner's approval;
- a specific rule id, never a bare `nosemgrep`;
- a reason written beside it;
- an entry in this ADR.

`noqa`, `type: ignore` and `eslint-disable` remain banned outright, and none appear in the
codebase.

**Approved exceptions.**

| File                                                | Rule                           | Reason                                                                                                                                                                                     |
| --------------------------------------------------- | ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `apps/api/src/commerce_api/auth/breach.py`          | `insecure-hash-algorithm-sha1` | SHA-1 is required by the HIBP k-anonymity protocol and is not used for security                                                                                                            |
| `apps/api/src/commerce_api/notifications/render.py` | `direct-use-of-jinja2`         | Flask-only audit rule; email HTML templates are always autoescaped, with `StrictUndefined`, and a unit test proves customer text arrives escaped. Approved by the owner 2026-12-12 (CP-8). |

**Consequences.** CI's Semgrep gate is green again, and the exception is visible in code review.
If HIBP ever offers another hash, remove the exception.
