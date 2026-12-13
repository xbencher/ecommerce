# 0020 — Gift cards, campaigns, shipping zones, retention, rotation and alerting

**Context.** CP-12 is split in two (owner decision). 12a builds what earlier checkpoints
deferred here:

- gift cards, sending newsletter campaigns and shipping zones (deferred by CP-9);
- operational work from the open-risk table: retention sweeps, TOTP key rotation, rotating
  the revalidation secret, share-card photos for WebP uploads, and alerting.

12b is the brief's verification and release work.

## Decisions

### Shipping zones

- A zone is a set of GST state codes with its own rate, free-over threshold and delivery
  window, stored in the versioned store settings (ADR 0017).
- Every state code appears in at most one zone. A state no zone covers uses the default rate.
- The rate is chosen on the server from the shipping address's state, like every other price.

### Gift cards

- **A gift card is a payment, not a discount.** It is treated as a multi-purpose voucher, so
  the order's GST and total are computed as without it. The card pays part of the total:
  `amount_due = total − gift_card`.
  - An order paid in full by card has no Razorpay session and is marked paid at once.
  - The checkout confirms the amount due as well as the total
    (`expected_amount_due_minor`), so a balance that changed between bag and payment is
    caught.
- **Codes.** 16 characters, Crockford base32 (80 bits). Only the SHA-256 and the last four
  characters are stored. The full code is shown once, in the issue response.
  - Redemption attempts are rate-limited per shopper (10 per 10 minutes) and per IP (30), so
    codes cannot be guessed.
  - A cancelled, expired or empty card says which. Only someone who already holds the code
    sees that, and it tells the real holder what to do.
- **Ledger.** `gift_card_entries` is append-only: issue, redeem, release, restore. The
  application role has no UPDATE, DELETE or TRUNCATE on it. The balance is the sum of the
  entries.
  - The card row is locked (after the coupon, in a fixed order) for the redemption.
  - An unpaid order that expires releases its redemption.
- **Refunds to a card are four-eyes**, like money refunds (ADR 0016): one person requests
  (`refunds:initiate`) and another approves (`refunds:approve`). The database enforces it
  (`decided_by_id <> requested_by_id`). An approved restore credits the card and extends its
  expiry by 90 days.
- **One code field.** The bag has one field for codes. A 16-character code is tried as a gift
  card first and falls back to a coupon; nothing reveals which kinds of code exist.

### Newsletter campaigns

- **Content.** Plain text written in the admin and sent as text and HTML from one escaped
  template: no HTML from staff reaches an email.
- **Sending.** The worker queues confirmed subscribers into the email outbox in batches of 500
  with a cursor. A dedupe key (`campaign:{id}:{subscriber}`) makes a resumed run send nothing
  twice.
- **Checked again when each email goes out.** The email is skipped if the address is now
  suppressed, the subscriber has unsubscribed, or the campaign was cancelled.
- **Unsubscribing.** Every campaign email carries RFC 8058 `List-Unsubscribe` and
  `List-Unsubscribe-Post` headers. The one-click POST goes to a storefront route, which
  forwards it to the API's signed unsubscribe.
- **Suppressions.** A permanent delivery failure (hard bounce) adds the address to
  `email_suppressions`; staff can add and remove entries. Marketing email never goes to a
  suppressed address.
- **Transactional email goes first.** Order, account and security email is claimed before
  campaign email, so a large send never delays a password reset.

### Retention (daily, 03:41)

Every sweep is database-first: a row stops pointing at an object (committed) before the
object is deleted. A failed delete therefore leaves only an unreferenced file, which the
orphan sweep removes later; nothing a live row points at is deleted.

| What                                                               | Removed after                   |
| ------------------------------------------------------------------ | ------------------------------- |
| Customer upload used by no saved design and no order               | 30 days                         |
| Print bundle of a delivered, cancelled, returned or refunded order | 180 days after the order closed |
| Proof of such an order                                             | 3 years (the limitation period) |
| Object under a known prefix that no row points at                  | 2 days after it was written     |

- **Purge markers.** `proof_purged_at` and `print_file_purged_at` record a removal. The
  renderer never draws a removed print file again. The admin says the files were removed, and
  a print-file download answers 410 `file_purged`.
- **Known prefixes only.** One registry lists, per bucket, the prefixes the code writes and the
  columns that point into them. Anything else (`seed/`) is never touched.
- **Registry guard.** A test fails if any `*_key` column in the schema is missing from the
  registry. A new key column cannot have its files swept away unnoticed.
- **Order age.** It is measured from the order's `updated_at`, which is never earlier than its
  closing, so the age can only be under-counted (kept longer), never over-counted.

### Share-card photos

- Uploaded photos keep their format, and the social card renderer (and several link-preview
  crawlers) cannot read WebP.
- A WebP product photo therefore gets a JPEG copy at upload (Pillow, at most 1200 px, alpha
  flattened onto white), in `product_media.card_key`.
- A worker job adds copies to photos uploaded before this (random order, 10 at a time), then
  revalidates the products it changed.
- The product page exposes one `card_image_url`: the SEO-chosen photo, else the first, as JPEG
  or PNG.
- **Rejected alternative:** converting in the storefront with sharp. The web image is built on
  Alpine (musl) and runs on distroless Debian (glibc), so it would need both libc builds of
  sharp and a change to the supply-chain configuration.

### Key rotation

- **TOTP secrets.** `TOTP_ENCRYPTION_KEY_PREVIOUS` is set only during a rotation.
  - Decryption tries the current key, then the previous one. The AES-GCM tag authenticates
    the key, so no wrong key can open a secret.
  - A secret opened with the previous key is re-encrypted on its owner's next sign-in.
  - `python -m commerce_api.auth.rotate_totp` moves the rest in locked batches. It is safe to
    re-run and reports any row neither key opens.
- **Revalidation secret.** The storefront also accepts `REVALIDATE_SECRET_PREVIOUS`. Restart
  web, then the worker, then clear it. Every secret is checked, so timing does not reveal
  which one matched.

### Alerting

- **Counters.** The API and worker count failure signals in Redis, one counter per minute:
  5xx answers, scanner outages, rejected webhook signatures, failed storefront revalidations.
  Counting never fails a request.
- **The minute check.** Every minute the worker evaluates the counters (five-minute window)
  and three database facts:
  - email that gave up after every retry;
  - email due more than 15 minutes ago and not yet sent;
  - designs whose render failed.

  It logs `alert.firing` and `alert.resolved` on changes, and stores the current set.

- **`GET /health/alerts`.** A bearer token (`ALERTS_TOKEN`) protects it; without the token
  configured the endpoint answers 404. It answers 503 while anything is firing, and
  `worker_silent` when the worker has not checked for three minutes. Any uptime monitor can
  poll it and page, so the store needs no paging service of its own.
- **Not counted.** Skipped campaign emails and single hard bounces are routine and never fire.

## Consequences

- Removed proofs cannot come back. Migration 0011 can still be rolled back: the old proof rule
  returns as `NOT VALID`, binding new writes and leaving purged rows alone, and re-applying
  the migration marks those rows purged again.
- Without an uptime monitor polling `/health/alerts`, alerts reach only the logs. Setting one
  up is part of the production runbook (12b).
- Gift-card GST treatment (multi-purpose voucher) should be confirmed with the tax adviser,
  like the shipping tax note in ADR 0014.
