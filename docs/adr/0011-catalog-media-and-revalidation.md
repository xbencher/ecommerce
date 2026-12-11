# 0011 — Catalog, media storage and storefront revalidation

**Context.** CP-4 adds the catalog API and the admin catalog module. The brief asks for:

- nested categories with per-category attributes;
- products and variants;
- a media gallery uploaded to R2;
- rich descriptions;
- related products;
- publish, schedule and draft states;
- SEO for each entity;
- 301 redirects when a slug changes;
- Redis caching with tag invalidation;
- an on-demand revalidation webhook to Next.js.

Several details were left open. Each choice below takes the more secure option first, then the
faster one.

**Decisions.**

- **Optimistic concurrency.** Every update carries `expected_updated_at`. If it doesn't match,
  the update returns `409 stale`, so two admins never silently overwrite each other. PATCH bodies
  change only the fields that were sent (`model_fields_set`). Sending an empty value is an error
  unless the column can be null.
- **Visibility is decided when reading.** A product is public if:
  - it is `published`, or it is `scheduled` and its `publish_at` time has passed;
  - it isn't deleted;
  - its category and every ancestor category are active.

  Scheduling also queues a revalidation job (arq `_defer_until`) for `publish_at`, so cached
  pages change at that moment without a cron job.

- **Prices need their own permission.** Setting or changing any price, on a product or a
  variant, requires `pricing:update` on top of `products:update`. The admin UI doesn't render
  price inputs for people without that permission, so their saves never trip the check.
- **Variants follow the category's variant axes.** Each variant has exactly one value for each
  axis attribute. Each combination is unique and SKUs are unique. Deleting a variant is a soft
  delete, because order history references it. A SKU is never reused.
- **Slugs and redirects.**
  - Product slugs are globally unique.
  - Changing a product's slug or category, or a category's slug, records a 301 from the old
    path. Deleting a product records a 301 from its path to its category.
  - Redirect chains are flattened when written (A→B then B→C stores A→C), so the storefront
    makes at most one hop.
- **Rich text is Markdown, rendered on read.** The source is capped at 20,000 characters. It is
  rendered with `markdown-it-py` with raw HTML turned off, then cleaned by `nh3`, an
  allowlist-based sanitiser:
  - it allows only formatting, lists, tables and links;
  - it allows only `https` and `mailto` URLs;
  - it adds `rel="noopener noreferrer nofollow"` to links.

  We store the source rather than HTML, so a sanitiser fix applies to existing content too.

- **Uploads are the raw image bytes, not multipart.**
  - The admin Server Action checks the type and size, then sends the file as the request body.
    The alt text and variant go in the query string.
  - The API streams the body and stops at 15 MB.
  - Pillow identifies the format from the file's magic bytes. JPEG, PNG and WebP are allowed.
    The declared content type is ignored.
  - Images over 40 megapixels are refused. That check runs before decoding, and Pillow's
    decompression-bomb warning is treated as an error.
  - Every image is re-encoded, which strips EXIF, GPS data and anything appended to the file.
  - The server picks the storage key (`products/{id}/{uuid7}.{ext}`), so a filename is never
    used as a path.
  - Image processing runs in a worker thread, at most two at a time.
- **Bucket access.**
  - The API is the only writer, with its own key pair limited to that bucket.
  - Objects are readable by anyone and served with `Cache-Control: public, max-age=31536000,
immutable`. That is safe because a key is never overwritten.
  - In production the bucket is Cloudflare R2 behind its public domain. Locally and in CI it is
    SeaweedFS 4.56 (`weed mini`):
    - it runs as non-root with a read-only root filesystem;
    - it sits on its own `media` network, shared only with the API;
    - it is published only on loopback;
    - it has the same identities as R2: `app` can read, write and list the bucket, `anonymous`
      can only read;
    - it has the `local-media` profile in the production overlay, so it never starts there.
- **Media lifecycle.** Deleting an image removes its database row first, then the object. If the
  object delete fails, the result is an unreferenced object, never a broken image. If an upload's
  commit fails, its object is deleted. Soft-deleted products keep their images, so they can be
  restored and past orders can still show them.
- **Caching.**
  - The public catalog reads (navigation, category pages, product pages) are cached in Redis as
    `cache:<key>`.
  - Each entry is listed in sets `cachetag:<tag>`. The tags are `catalog:nav`, `category:<id>`,
    `product:<id>` and `redirects`.
  - A write commits first, then drops the tagged entries and queues a revalidation job.
  - If Redis is down, reads go to Postgres and invalidation is logged. A cache outage never
    becomes a catalog outage.
- **Revalidation webhook (worker → storefront).**
  - The arq worker drops the API's cache for the tags again. That closes the race with a read
    that started before the commit.
  - It then POSTs `{"tags": [...]}` to `/api/revalidate` on the web app with these headers:
    - `X-Revalidate-Timestamp`;
    - `X-Revalidate-Signature: sha256=HMAC-SHA256(REVALIDATE_SECRET, "<timestamp>.<body>")`.
  - The route handler:
    - reads at most 16 KiB;
    - compares the signature in constant time;
    - rejects timestamps more than 300 s from the current time;
    - validates the body strictly (1–200 tags, each matching
      `^[a-z][a-z0-9_-]*(:[0-9a-f-]{1,64}|:[a-z]+)?$`);
    - calls `revalidateTag(tag, { expire: 0 })`, so prices are never served stale;
    - gives the same 401 for every failure.
  - The worker retries network errors and 408, 425, 429, 500, 502, 503 and 504 responses with
    backoff, up to 6 attempts. It doesn't retry any other status.
  - The secret must be at least 32 characters. It is validated when the server starts, never at
    `next build`. No secret is needed or baked in at build time.
- **Rate limits.**
  - Admin catalog reads: 1,200 per minute.
  - Admin catalog writes: 300 per minute.
  - Uploads: 60 per 10 minutes.
  - Public catalog reads: 1,200 per minute per client IP. This is generous because the storefront
    server makes these calls and caches the results. The edge WAF limit (CP-11) is the real
    control for crawlers.
- **Scheduled times are entered in India Standard Time.** `datetime-local` has no time zone. The
  admin form labels the field "IST" and appends `+05:30`. The API stores UTC.

**Consequences.**

- Nothing deletes objects that end up unreferenced: an object delete that failed, or a crash
  between commit and cleanup. A sweep comparing bucket keys with `product_media` is scheduled
  with the CP-12 operational jobs.
- A captured webhook could be replayed within its 5-minute window. A replay only expires the same
  cache tags again, which is safe because revalidation is idempotent and rate-bounded by the
  worker queue.
- Locally, SeaweedFS's internal master, volume and filer ports have no authentication. They are
  reachable only on the isolated `media` network, never published, and SeaweedFS doesn't run in
  production.
