# Backup and restore

How the store is backed up, how to restore it after a loss, and the drill that proves a backup
works. Reasons are in ADR 0021. Commands assume Docker Compose. In production, prefix
`COMPOSE="docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file /etc/<brand>/env"`
to each script (they read `COMPOSE`), and use the same files for any `docker compose` command.

## What a backup holds

`sh infra/scripts/backup.sh [parent-folder]` writes a new folder named after the UTC time, and
prints its path:

| File              | Contents                                                                                                                                                 |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `database.dump`   | `pg_dump` of the store database in custom format (zstd). A consistent snapshot; the store stays open.                                                    |
| `buckets.tar`     | Every object in the catalog-media and customer-uploads buckets, with content type and cache policy, from `python -m commerce_api.bucket_archive export`. |
| `pg_dump.version` | The `pg_dump` version, to pick a matching `pg_restore`.                                                                                                  |
| `SHA256SUMS`      | Checksums of the two data files.                                                                                                                         |

Not in a backup, on purpose:

- **Redis.** It holds sessions, rate-limit counters, job queues and alert state, all of which
  rebuild themselves. After a restore everyone signs in again.
- **Secrets.** The env file lives in the host secret store. Without the same
  `TOTP_ENCRYPTION_KEY`, every authenticator must be set up again; without the same
  `ORDER_LINK_SECRET`, emailed order links stop working. Keep the env file backed up
  separately, in the secret store, never beside the data.
- **Roles and passwords.** The role script (`infra/postgres/init/01-roles.sh`) creates them
  on a new cluster, with passwords from the env file.

## Keeping backups safe

The folder holds customer names, addresses, emails, phone numbers and uploaded photos.

- It is created private (`umask 077`). `backups/` is git-ignored.
- **Encrypt before it leaves the host**, for example with `age` to a public key whose private
  key is kept offline:

  ```sh
  tar -cf - -C backups "$stamp" | age -r "$BACKUP_PUBLIC_KEY" > "$stamp.tar.age"
  ```

- Copy the encrypted file to storage in another account or region (for example an R2 bucket
  with object lock, written with a key that can put but not delete).
- Delete the plain folder afterwards.

## Schedule (production)

Every night at **02:30 UTC** from the host's cron or a systemd timer: back up, encrypt, copy
off the host, remove the plain copy.

- Keep 14 daily, 8 weekly and 12 monthly copies, plus one copy a year for as long as GST
  rules require accounts and invoices to be kept (72 months after the year's annual return
  is due; confirm with your tax adviser).
- Never schedule a backup across **03:41 UTC**. The storage sweep deletes objects then, and an
  object deleted between the dump and the archive would be missing from the backup.
- Alert if a night's copy does not arrive (most heartbeat monitors can watch this too).

## The drill

`sh infra/scripts/restore-drill.sh [backup-folder]` proves a backup restores, without touching
the live store. With no folder it takes a fresh backup first. It:

1. checks the SHA-256 sums;
2. restores the dump into a throwaway Postgres (same pinned image and role script, memory
   only, no network) and compares every table's row count and an md5 of its contents with
   the live database;
3. imports the bucket archive into a throwaway SeaweedFS (memory only), exports it again and
   compares every object byte for byte;
4. removes both throwaway containers, pass or fail.

It ends with `drill passed`, or with a non-zero status and the difference. Run it:

- on staging after every deploy that adds a migration;
- monthly on a copy of a real production backup (on a staging host: the backup holds
  personal data and must not be restored to a laptop);
- after any change to these scripts.

On a busy store, writes made between the backup and the comparison show up as differences in
step 2. Run the drill on staging, or in a quiet hour, and read which tables differ.

Last run: 13 Dec 2026, local stack: 62 tables, 29 objects, passed.

## Restoring after a loss

Follow these in order. Have the env file from the secret store first.

1. **Stop traffic.** Pause the tunnel's public hostnames, or stop `web` and `admin`, so no
   orders are taken on a half-restored store.
2. **Decrypt the backup** on the host and check it: `cd <folder> && sha256sum -c SHA256SUMS`.
3. **Database.** For a fresh cluster, start Postgres alone so the role script runs:
   `docker compose up -d postgres`. Then:

   ```sh
   docker compose exec -T postgres sh -c \
     'pg_restore --exit-on-error --clean --if-exists -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
     < <folder>/database.dump
   ```

   `--clean --if-exists` replaces what is there. To restore over a damaged but running
   database, take a backup of it first, in case the old data is needed later.

4. **Buckets.** Start the API without traffic (`docker compose up -d api`; `migrate` runs
   first and finds nothing to do), then:

   ```sh
   docker compose exec -T api python -m commerce_api.bucket_archive import < <folder>/buckets.tar
   ```

   Objects are put back under their keys. Objects already present are overwritten with the
   same bytes. Objects added since the backup stay, and the nightly sweep removes the ones no
   row refers to.

5. **Start everything** (`docker compose up -d`) and check:
   - `docker compose ps` shows every service healthy;
   - a product page, the admin sign-in, and an order from before the loss open;
   - **Orders** shows nothing newer than the backup. Orders and payments after it are lost
     from the store. Find them in the Razorpay dashboard (payments after the backup's time)
     and in sent email, and re-create or refund them.

6. **Re-open traffic**, then write down what was lost, as for any incident.

Redis starts empty: everyone signs in again and bags of signed-out shoppers are gone.
