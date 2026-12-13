# 0021 — Verification and release: browser journeys, backups, restore drill, heartbeat alerts

**Context.** CP-12b is the brief's release checkpoint: Playwright journeys for purchase,
customisation and admin; at least 85% API coverage; ZAP, Schemathesis and Trivy reports; a
backup and restore drill; and a production deploy runbook. Earlier checkpoints left two
questions open: how alerts reach a person when the API is never public, and how to roll back
a release that ran a migration.

## Decisions

### Browser journeys (`e2e/`)

- One serial journey, through the real stack only: no fixtures, no seeded accounts, no mocked
  network.
  1. An admin is created with the bootstrap command, signs in, sets up an authenticator (the
     code is computed in the API container, with the secret on stdin) and issues a gift card.
  2. A shopper personalises the seeded bandana (base, colour, material, monogram), adds it to
     the bag, applies the card and places the order.
  3. The admin finds the paid order in design review and opens its design.
- **The card pays in full**, so no payment provider is involved, and the run never needs
  Razorpay keys. The Razorpay path is covered by the API tests against a signature-checking
  fake (ADR 0014).
- **Turnstile** uses Cloudflare's always-pass test keys; the test waits for the widget's
  token, as a person would.
- **Each step waits for the page to move on** (for example, the step heading changing) rather
  than for a fixed time, so a click that lands before hydration is retried, not lost.
- **Chromium only.** The pages use no browser-specific APIs, and visual and accessibility
  checks across browsers are Lighthouse's job. More browsers can be added in
  `e2e/playwright.config.ts`.
- **In CI** the `e2e` job runs after the images build, on the composed stack with the demo
  seed. The report and any failure traces are uploaded for 14 days.
- **New dependency:** `@playwright/test` 1.65.2 (released 1 Dec 2026, past the 7-day
  cooldown), only in the `e2e` workspace package. Its browser comes from Playwright's own
  pinned build.

### What the journeys found

Two defects that every API test missed, now fixed with regression tests:

1. **Checkout refused gift-card-paid orders when no payment provider was configured.** The
   route asked for a gateway before it knew whether anything was left to pay. It now prices
   the bag first:
   - without a provider, an order the card pays in full is placed and paid;
   - an order with anything left to pay is still refused before it exists, so no stock is
     held for an order that cannot be paid.
2. **The admin order page crashed on any discount or gift card.** It passed deductions to the
   price formatter as negative amounts, which the formatter rejects. The rows are now built
   by a tested helper that keeps amounts positive and marks deductions.

### Coverage

- `pytest --cov` reports **88%** (branch coverage), against the 85% floor already enforced in
  CI by `fail_under`.

### Backups

- `infra/scripts/backup.sh` writes the database as a `pg_dump` (custom format, zstd), the two
  buckets as a tar stream, and SHA-256 checksums.
- **The buckets are archived through the application** (`python -m commerce_api.bucket_archive`),
  using the same S3 client and credentials as the API. So the same command works against
  SeaweedFS locally and R2 in production, and no new tool is needed.
  - Each object keeps its content type and cache policy.
  - Objects are streamed one at a time, bounded at 256 MiB each.
  - On import, any archive member that is not a plain file under `media/` or `uploads/`, or
    whose key could escape its prefix, is refused, so a tampered archive cannot write
    elsewhere.
- **Backups hold personal data.** Files are created private, `backups/` is git-ignored, and
  the runbook requires encryption (for example `age`) before a copy leaves the host.
- **Not backed up:**
  - Redis: sessions, rate limits, queues and alert state, all of which rebuild themselves;
  - secrets: the env file is kept in the secret store, not beside the data;
  - roles: the role script recreates them.
- **Backups don't run across the nightly storage sweep (03:41 UTC)**, the only job that
  deletes objects.

### Restore drill

- `infra/scripts/restore-drill.sh` restores into **throwaway containers**, from the same
  pinned images, with memory-only storage. It never touches the live store.
  - The database container has no network; the dump goes in through `docker exec`.
  - It compares every table's row count and an md5 of its rows with the live database.
  - It compares every bucket object byte for byte after a full import and export.
- The throwaway cluster uses the live superuser's name, because the dump names it as the
  owner of the schemas the role script creates.
- First run: 62 tables and 29 objects, all identical.

### Alerts reach a person through a heartbeat

- The API is never routed to the internet (ADR 0004, 0019), so an outside monitor cannot poll
  `/health/alerts`. The operations runbook from 12a said to do so; that was wrong.
- **Instead,** `infra/scripts/alert-heartbeat.sh` runs on the host every minute.
  - It asks the API, from inside its container (the token never reaches the host shell).
  - It pings an outside heartbeat URL only when nothing is firing.
  - A missed ping pages someone. That also covers the host, Docker or the API being down,
    and the worker stopping (`worker_silent`, after 180 s without a check).
- The heartbeat URL is a credential (it can fake a healthy store). It is kept in a root-only
  file and passed to `curl` on stdin, so it never appears in the process list.

### Releases and rollback

- **Expand-then-contract migrations, from now on.** A release only adds to the schema
  (tables, nullable or defaulted columns, new constraints validated separately). It removes or
  narrows what the previous release used one release later.
  - So the previous release always runs on the current schema, and a rollback is a rollback
    of images.
  - `downgrade` stays refused in staging and production (ADR 0009). If a rollback still
    cannot run, the answer is the pre-deploy backup.
- Every production deploy is preceded by a backup and by the same release on staging,
  including the k6 load test there.

## Consequences

- **Gates.** CI gains one gate, the browser journeys. No existing gate was loosened.
- **Two new scripts to keep working:** the drill must be run after changes to backups,
  storage or the role script, and is part of the release checklist.
- **Restores lose recent orders.** A restore loses orders made since the last backup (at
  worst a day). They can be found in Razorpay and in sent email; the restore runbook says how.
  Shortening that window needs continuous WAL archiving (for example pgBackRest to R2). That
  is left for when order volume justifies it, and is recorded as a risk.
