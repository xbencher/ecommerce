# Operations runbook

How to run the store day to day: rotating secrets, answering alerts, and what the retention
sweeps remove. Background and reasons are in ADR 0020. Commands assume Docker Compose; in
production run the same commands in the API or worker container.

## Rotating the TOTP encryption key

Staff and customers who use an authenticator app keep signing in throughout.

1. Generate a new key: `openssl rand -hex 32`.
2. In `.env`, move the current value of `TOTP_ENCRYPTION_KEY` to `TOTP_ENCRYPTION_KEY_PREVIOUS`
   and put the new key in `TOTP_ENCRYPTION_KEY`.
3. Restart the API: `docker compose up -d api`. Each person who signs in now is moved onto
   the new key.
4. Move everyone else:

   ```sh
   docker compose run --rm api python -m commerce_api.auth.rotate_totp
   ```

   It prints `moved N, already current N, unreadable N, remaining N`, and exits with 2 if any
   row could not be opened.

5. When `remaining` is 0, clear `TOTP_ENCRYPTION_KEY_PREVIOUS` and restart the API again.

If `unreadable` is not 0, those accounts' secrets open with neither key: the row was changed
by hand, or a key was lost. Those people cannot pass two-factor until it is set up again:

- **Staff:** a Super Admin uses **Reset** on the staff page. It clears the password and
  authenticator, ends their sessions and sends a new invitation.
- **Customers:** there is no self-service path yet, because switching two-factor off needs a
  working code. After confirming the customer's identity, an operator clears it with the
  migrator role, then the customer can sign in with their password and set it up again:

  ```sql
  UPDATE users SET totp_secret_encrypted = NULL, totp_enabled_at = NULL
  WHERE id = '<user id from the rotate_totp log>' AND kind = 'customer';
  ```

## Rotating the revalidation secret

The worker signs catalog-change webhooks to the storefront with this secret.

1. Generate a new secret: `openssl rand -hex 32`.
2. In `.env`, move the current `REVALIDATE_SECRET` to `REVALIDATE_SECRET_PREVIOUS` and put the
   new one in `REVALIDATE_SECRET`.
3. Restart the storefront first, then the worker:

   ```sh
   docker compose up -d web
   docker compose up -d worker
   ```

   The storefront accepts both secrets in between.

4. Clear `REVALIDATE_SECRET_PREVIOUS` and restart the storefront again.

## Alerts

### Set up the monitor

1. Set `ALERTS_TOKEN` in `.env` (`openssl rand -hex 32`) and restart the API.
2. Point an uptime monitor (Cloudflare health checks, UptimeRobot or similar) at
   `https://<api host>/health/alerts`, with the header `Authorization: Bearer <ALERTS_TOKEN>`.
3. Have it page on any status other than 200, checking every minute.

Without a token the endpoint answers 404 and alerts appear only in the logs, as `alert.firing`
and `alert.resolved` events.

### What each alert means

| Alert                  | Fires when                                                          | First check                                                                         |
| ---------------------- | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `worker_silent`        | The worker has not checked alerts for 3 minutes                     | `docker compose ps worker`, worker logs. Email, renders and refunds are paused too. |
| `server_errors`        | 10 or more 5xx answers in 5 minutes                                 | API logs, `http.unhandled_exception`; `/health/ready`                               |
| `scanner_down`         | An upload found ClamAV unreachable                                  | `docker compose ps clamav`; uploads answer 503 until it is back                     |
| `webhooks_rejected`    | 3 or more Razorpay webhooks with a bad signature in 5 minutes       | `RAZORPAY_WEBHOOK_SECRET` matches the Razorpay dashboard                            |
| `revalidation_failing` | The storefront refused, or never answered, a catalog-change webhook | Worker logs `worker.revalidate_*`; `REVALIDATE_SECRET` and `REVALIDATE_URL`         |
| `email_failing`        | An email gave up after every retry in the last 5 minutes            | SMTP relay and credentials; worker logs `email.gave_up`                             |
| `email_backlog`        | Email due more than 15 minutes ago has not gone out                 | Worker running? SMTP reachable?                                                     |
| `renders_failing`      | A design's proof or print file failed to render                     | Admin, Designs: the design shows the error; fix it, then redraw                     |
| `state_unreadable`     | The API could not read the alert state from Redis                   | `/health/ready`; Redis                                                              |

Store pages stay up during most of these. A stale page from `revalidation_failing` corrects
itself within the cache life (1 hour).

## Retention

The worker runs the sweeps daily at 03:41.

| What                                                                     | Removed after                   |
| ------------------------------------------------------------------------ | ------------------------------- |
| Customer image no saved design and no order uses                         | 30 days                         |
| Print bundle of a delivered, cancelled, returned or refunded order       | 180 days after the order closed |
| Proof of such an order                                                   | 3 years after the order closed  |
| Stored file no record points to (a failed delete, an interrupted upload) | 2 days                          |

Admins see a note on designs whose files were removed, and the print-file download says so.
Removed files cannot be recovered except from bucket backups.

The sweeps log `retention.*` events with counts. A `retention.delete_failed` event means
storage refused a delete: the record has already let go of the file, and a later run retries.

## Share-card photos for WebP images

A product photo uploaded as WebP also gets a JPEG copy, used for share previews on social
sites. Photos uploaded before 12a get theirs from a worker job that runs every ten minutes.
Until a photo has its copy, that product's share card shows just the name and price.
