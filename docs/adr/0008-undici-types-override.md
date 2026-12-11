# 0008 — `undici-types` override and `@types/node` 22.20.7

**Context.** CP-0's lockfile pinned `@types/node@22.20.8`, published 2026-12-10. That is inside the
7-day cooldown (ADR 0002), so any new resolution, such as adding a workspace package, fails. Every
`@types/node` 22.20.x depends on `undici-types@~6.21.0`; that release has no provenance while
earlier releases did, so `trustPolicy: no-downgrade` rejects it.

**Decision.** Pin `@types/node@22.20.7` (published 2026-11-25) and override `undici-types` to
`6.29.1` (2026-10-15, SLSA provenance, same major). Both policies stay unchanged and pass; no
cooldown exception was added.

**Consequences.** `undici-types` is types-only and backwards compatible within 6.x; typecheck and
builds pass. Remove the override once `@types/node` 22.x depends on an attested `undici-types`.
