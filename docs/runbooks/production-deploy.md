# Production deploy

How to put the store into production on one Linux host behind Cloudflare, and how to ship
each later release. Related runbooks: `cloudflare.md` (tunnel, WAF, cache, Access),
`operations.md` (rotation, alerts, retention) and `backup-restore.md`. Decisions are in
ADR 0004 (topology), ADR 0019 (hardening) and ADR 0021 (release).

Throughout, `dc` means:

```sh
dc() { docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file /etc/<brand>/env "$@"; }
```

## 1. Before the first deploy

### Host

- A current Ubuntu LTS or Debian stable host with automatic security updates, full-disk
  encryption, NTP time sync and SSH by key only.
- Docker Engine and the Compose plugin from Docker's own repository.
- A firewall that denies all inbound traffic except SSH from your addresses. The stack
  publishes no ports: Cloudflare reaches it only through the tunnel, which dials out.
- At least 4 CPUs, 8 GB of memory and 60 GB of disk (Postgres, ClamAV signatures, images).

### Accounts and DNS

- **Cloudflare:** the zone, a tunnel, WAF rules, cache rules and Access for the admin host.
  Follow `cloudflare.md`.
- **Cloudflare R2:** two buckets.
  - `catalog-media`: public, on a custom domain such as `media.example.com`.
  - `customer-uploads`: private, with no public domain.
  - One API token scoped to Object Read & Write on these two buckets only.
- **Razorpay:** live keys, and a webhook to `https://<shop host>/api/webhooks/razorpay` for
  the payment events. Its secret goes in `RAZORPAY_WEBHOOK_SECRET`.
- **Turnstile:** a widget for the shop and admin hostnames. Its site key and secret replace
  the test keys; staging and production refuse the test keys.
- **Email:** an authenticated SMTP relay (Postmark, SES, Mailgun or similar) and DNS for the
  sending domain. See the next section.
- **Heartbeat monitor:** a check with a 1-minute period and a 3-minute grace, for example
  Healthchecks.io or a heartbeat monitor in UptimeRobot or Better Stack (section 5).

### Email authentication (SPF, DKIM, DMARC)

Without these, order emails land in spam or are refused. For the domain in `EMAIL_FROM`:

1. **SPF:** one TXT record on the domain, listing only the relay, for example
   `v=spf1 include:<relay's SPF domain> -all`. A domain may have only one SPF record: merge
   it with any existing one.
2. **DKIM:** add the CNAME or TXT records the relay gives you, then verify the domain in the
   relay's dashboard.
3. **DMARC:** a TXT record at `_dmarc.<domain>`. Start with
   `v=DMARC1; p=none; rua=mailto:dmarc@<domain>; adkim=s; aspf=s`. After two weeks of clean
   reports, move to `p=quarantine`, then `p=reject`.
4. Send a test order email to a Gmail address and check **Show original**: SPF, DKIM and
   DMARC must all say `PASS`.

## 2. The env file

Secrets live only in `/etc/<brand>/env`, owned by root, mode `0600`, rendered from the host
secret store. They are never in the repository or an image.

1. Start from `.env.example` and generate the random secrets the way
   `infra/scripts/init-env.sh` does (`openssl rand -hex 32` for each).
2. Then set, at least:

| Setting                                                                     | Production value                                                       |
| --------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| `ENVIRONMENT`                                                               | `production`                                                           |
| `BRAND_NAME`                                                                | `GenzCorners`                                                          |
| `SITE_URL`, `ADMIN_URL`                                                     | `https://shop.example.com`, `https://admin.example.com`                |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`                                | The real widget's keys                                                 |
| `S3_ENDPOINT_URL`, `S3_PRESIGN_ENDPOINT_URL`                                | `https://<account-id>.r2.cloudflarestorage.com` (both)                 |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`                                  | The scoped R2 token                                                    |
| `MEDIA_PUBLIC_BASE_URL`                                                     | `https://media.example.com`                                            |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`         | Live keys (`rzp_live_…`); production refuses test keys                 |
| `IMAGE_CDN`                                                                 | `cloudflare` once Image Transformations are on for the zone            |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD` | The relay; `SMTP_SECURITY` is `starttls` or `tls`                      |
| `EMAIL_FROM`                                                                | A plain address on the authenticated domain, e.g. `orders@example.com` |
| `ORDER_LINK_SECRET`, `ALERTS_TOKEN`                                         | Random, 32+ characters                                                 |
| `CLOUDFLARE_TUNNEL_TOKEN`                                                   | From the tunnel (`cloudflare.md`)                                      |
| `ADMIN_IP_ALLOWLIST`                                                        | Optional office CIDRs; Cloudflare Access already guards the admin      |

The API, worker and apps check these at start and refuse to start on a missing, weak or
local-only value. A container that keeps restarting will say which one in its log.

3. Back up the env file in the secret store. Without the same `TOTP_ENCRYPTION_KEY` and
   `ORDER_LINK_SECRET`, a restored store loses every authenticator and emailed link.

## 3. First deploy

1. Check out the release tag on the host: `git fetch --tags && git checkout v<version>`.
2. Build and start: `dc up -d --build --wait --wait-timeout 300`.
   - `migrate` runs first as the migrator role and stops. The API and worker start only
     after it succeeds.
   - Nothing listens on the host: visitors reach web and admin only through `cloudflared`,
     which connects out to Cloudflare.
3. Create the first admin, then sign in at the admin URL and set up the authenticator:

   ```sh
   dc exec api python -m commerce_api.auth.bootstrap --email you@example.com --name "Your Name"
   ```

4. In **Admin → Settings**, save **Legal entity** (which sets the GST state), **Shipping**
   and **Checkout**. Checkout answers "unavailable" until all three are saved. The demo seed
   refuses to run in production.
5. Add the catalog in **Admin → Products**, and invite the rest of the staff from
   **Admin → Staff**.
6. Set up the alert heartbeat (section 5) and nightly backups (`backup-restore.md`).
7. Smoke test, still with the shop behind Cloudflare Access or a maintenance rule:
   - `dc ps` shows every service healthy;
   - the home page, a product page and the customiser load, and the admin sign-in works;
   - place a real order with a ₹1 product and a real card, then refund it from the admin.
     The payment, the webhook, the invoice, the order email and the refund all show up;
   - run the restore drill (`backup-restore.md`) on staging with that night's backup.
8. Open the shop: remove the Access policy or maintenance rule from the shop hostname.

## 4. Later releases

1. Read the release's ADRs and the "Open risks" changes in `docs/security/status.md`.
2. Deploy to **staging** first, the same way, and let CI's checks pass on the tag:
   format, lint, types, tests, the browser journeys, ZAP, Schemathesis, Trivy and the
   JavaScript budget.
3. Run the load test against staging (not production; it creates real bags):

   ```sh
   docker run --rm -i -e BASE_URL=https://staging-shop.example.com \
     grafana/k6:2.4.0@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276 \
     run - < infra/k6/storefront.js
   ```

   The thresholds in the script fail the run on more than 1% errors or a slow p95.

4. Back up production (`backup-restore.md`), then on the host:
   `git checkout v<version> && dc up -d --build --wait --wait-timeout 300`.
   Migrations run before the new API starts. Each container is replaced in turn, so expect
   a few seconds of errors on the service being replaced; deploy in a quiet hour.
5. Watch the heartbeat and the logs for 15 minutes.

### Rolling back

- **No migration in the release:** check out the previous tag and run `dc up -d --build`.
- **With a migration:** `downgrade` is refused in staging and production (ADR 0009).
  Migrations follow expand-then-contract (ADR 0021): a release only adds to the schema, and
  removes what the previous release used only one release later. So the previous release
  runs on the new schema: roll back the images as above. If it cannot, restore the backup taken in step 4
  (`backup-restore.md`), accepting the loss of orders since then, which you can find in
  Razorpay.

## 5. Alerts

The API is not reachable from the internet, so an outside monitor cannot poll it. A host
timer runs `infra/scripts/alert-heartbeat.sh` every minute instead. It asks the API on the
internal network whether any alert is firing, and pings the monitor only if none is. The
monitor pages when a ping is missed, which also covers the host, Docker or the API being
down.

1. Set `ALERTS_TOKEN` in the env file and restart the API: `dc up -d api`.
2. Put the monitor's heartbeat URL in a root-only file, e.g. `/etc/<brand>/heartbeat`
   containing `HEARTBEAT_URL=https://…`. Anyone holding that URL can fake a healthy store.
3. Add a cron entry for root (or a systemd timer):

   ```cron
   * * * * * cd /srv/<brand> && . /etc/<brand>/heartbeat && export HEARTBEAT_URL && COMPOSE="docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file /etc/<brand>/env" sh infra/scripts/alert-heartbeat.sh 2>&1 | logger -t alert-heartbeat
   ```

4. Test it: stop the worker (`dc stop worker`). After 3 minutes without a check the API
   reports `worker_silent`, the heartbeat stops and the monitor pages. Start it again.

What each alert means, and what to do, is in `operations.md`, "Alerts".
