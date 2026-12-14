# Architecture Decision Records

| #                                                | Decision                                                                                                                      | Status   |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------- | -------- |
| [0001](0001-toolchain-versions.md)               | Toolchain versions (TS 5.9, ESLint 9, redis-py 5, uvicorn workers)                                                            | Accepted |
| [0002](0002-supply-chain-cooldown.md)            | 7-day release cooldown, pinned digests and SHAs                                                                               | Accepted |
| [0003](0003-configuration-and-env-validation.md) | Configuration, `BRAND_NAME`, env validation at boot                                                                           | Accepted |
| [0004](0004-container-and-network-topology.md)   | Container hardening and network topology                                                                                      | Accepted |
| [0005](0005-data-store-least-privilege.md)       | Postgres roles and Redis ACL                                                                                                  | Accepted |
| [0006](0006-dast-gate-exceptions.md)             | ZAP gate exceptions (CSP until CP-11, storefront COEP)                                                                        | Accepted |
| [0007](0007-design-system.md)                    | Design system: tokens, themes, contrast gate, native primitives                                                               | Accepted |
| [0008](0008-undici-types-override.md)            | `@types/node` 22.20.7 + attested `undici-types` override                                                                      | Accepted |
| [0009](0009-data-model.md)                       | Data model: UUIDv7, money, DB-enforced guarantees, migrations, seed                                                           | Accepted |
| [0010](0010-authentication-and-sessions.md)      | Auth: BFF cookies, opaque rotating tokens, TOTP, CSRF, rate limits                                                            | Accepted |
| [0011](0011-catalog-media-and-revalidation.md)   | Catalog: concurrency, Markdown, raw-body uploads, R2/SeaweedFS, cache tags, HMAC revalidation                                 | Accepted |
| [0012](0012-storefront-catalog-rendering.md)     | Storefront: Cache Components + tags, hermetic ISR, URL filters, JSON-LD, search, sitemaps                                     | Accepted |
| [0013](0013-customization-engine.md)             | Customization: server pricing, scan-first private uploads, guest ownership, lazy canvas                                       | Accepted |
| [0014](0014-cart-checkout-and-payments.md)       | Checkout: re-priced bag, GST split, idempotent orders, Razorpay verified from its own records                                 | Accepted |
| [0015](0015-scanner-suppression-policy.md)       | Scanner suppressions: one owner-approved Semgrep exception (HIBP SHA-1) and the rule for more                                 | Accepted |
| [0016](0016-order-operations.md)                 | Orders: state machine, frozen-spec proofs, gapless GST invoices, four-eyes refunds, email outbox                              | Accepted |
| [0017](0017-admin-modules.md)                    | Admin: invitation-only staff, guarded roles, versioned settings, Markdown-as-nodes content, signed newsletter links           | Accepted |
| [0018](0018-customer-account.md)                 | Account: order history, checkout-valid saved addresses, wishlist, verified and moderated reviews                              | Accepted |
| [0019](0019-hardening-and-performance.md)        | Hardening: split CSP (admin nonce, strict storefront), real 404/308 from the proxy, one API error contract, tunnel, JS budget | Accepted |
| [0020](0020-deferred-features-and-operations.md) | Gift cards as payment, store-sent campaigns, shipping zones, retention sweeps, key rotation, alerting                         | Accepted |
| [0021](0021-verification-and-release.md)         | Release: browser journeys, backups and restore drill, heartbeat alerts, expand-then-contract migrations                       | Accepted |
| [0022](0022-storefront-street-look.md)           | Storefront look: street and ink themes, Anton capitals, outline artwork until photos                                          | Accepted |
