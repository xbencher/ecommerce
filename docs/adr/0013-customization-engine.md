# 0013 — Customization engine: builder, uploads, pricing and the storefront customizer

**Context.** CP-6 lets shoppers personalise a product before buying. They choose a base, a colour
and a material, upload an image, and add a monogram, all with a live preview. Price and delivery
date come from the server, and shoppers can save and share their designs. Admins define the zones,
options and prices per product. Customer files are untrusted and may be hostile. The customizer
page must meet the same Lighthouse targets and JavaScript budget as the catalog (ADR 0012, 150 KB
gzipped first-load).

**Decisions.**

- **The server is the only source of prices and dates.** The browser sends a design spec, a
  versioned list of selections. The API checks every selection against the live template:
  - options, values, zones and the custom-colour allowance;
  - text rules (length, lines, character set, palette, abuse filter);
  - that each image upload belongs to the caller.

  The API then quotes in integer paise. The total is the variant price plus option and value
  surcharges. Lead time is the template's base days plus the largest option or value lead time
  (not the sum, because the atelier works on them in parallel). Courier transit is a constant
  2–6 days until shipping zones arrive with checkout (CP-7). Dates count calendar days in
  `Asia/Kolkata`. Saved designs keep the normalised spec (for example an uppercased monogram) and
  are re-quoted when opened, never priced from storage.

- **Customer images: scan first, fail closed, re-encode, keep private.**
  - The web BFF route accepts an image only from the same origin (`Sec-Fetch-Site` and `Origin`)
    and with a valid CSRF header. It applies an image content-type allowlist and caps the body at
    25 MB before forwarding.
  - The API enforces the template's byte limit (at most 25 MB) on the stream and checks magic
    bytes.
  - It then scans the raw bytes with ClamAV before any decoder sees them. If the scanner is down,
    times out or answers anything unexpected, the API returns 503 and nothing is stored.
  - It decodes under pixel limits and re-encodes. That drops EXIF, ICC tricks and appended
    payloads, and SVG is refused outright.
  - Only the print file and a screen preview are stored, under random keys, in a **separate
    private bucket**. The browser sees them through short-lived presigned URLs (10 minutes by
    default). Settings refuse to start if the uploads bucket is the public media bucket.
  - Each owner may keep at most 50 uploads and 100 designs, with rate limits per owner and per
    IP.
  - Rejected: asynchronous scanning with quarantine. The design would show the file before it
    was scanned, and the flow is no simpler.
- **ClamAV runs as a hardened sidecar.** The image (`clamav/clamav:1.5.5-debian13-slim`) is
  pinned by digest and runs as uid 1000 with a read-only root filesystem. Its configuration is
  rendered into a tmpfs, and it sits on a private `scan` network shared only with the API.
  `freshclam` updates signatures every two hours (12 checks a day) in the foreground of the same container, and
  signatures persist in a volume. The stream limit is 30 MB, above the 25 MB upload ceiling. CI
  runs the same image as a service for the live scanner tests.
- **Guests can design; ownership is a secret held by the server.**
  - A guest gets a random 256-bit token, kept by the web app in an httpOnly cookie (`__Host-`
    prefix over HTTPS) for 30 days. Only its hash is stored by the API.
  - At sign-in, the web app claims the guest's uploads and designs for the account. It deletes
    the cookie only when the claim succeeds, so a failed claim can be retried.
  - Every read, update and delete is scoped to the caller's owner. Anything else answers 404,
    never 403, so object ids reveal nothing.
- **Sharing is an opaque token, not an id.** Sharing a design mints a random token; turning
  sharing off or on again rotates it. Shared pages are read-only, `noindex, nofollow`, and carry a
  `no-referrer` referrer policy so the token does not leak to other sites.
- **The preview is native Canvas 2D, client-only.**
  - Drawing: the mockup is tinted with a multiply blend, masked with `destination-in`, then
    overlaid with the material's texture. Images are clipped to their zone; text is fitted to
    its zone.
  - No canvas library (Konva, Fabric): about 3 KB of code against 50 KB or more, and none of
    their features are needed.
  - Rendering:
    - The canvas draws at its displayed size × device pixel ratio × zoom, never above the
      mockup's own resolution.
    - Tinted layers are cached per mockup, fill and size, so typing a monogram does not
      re-tint the whole product.
    - The first draw waits for an idle moment.
  - Accuracy: the preview is labelled as guidance. Server-side compositing for the atelier's
    production proof is deferred to order review (CP-8).
- **The customizer page loads in two stages.** The server renders the page shell: breadcrumbs,
  heading, the mockup as an optimised `<img>` (the LCP), and a status line.
  - The editor (steps, quoting, uploads) and the canvas are separate chunks fetched after
    hydration (`React.lazy` and `next/dynamic` with `ssr: false`).
  - The canvas sits in the same grid cell as the poster, so it replaces it without layout
    shift.
  - Browser-side validation of stored state and upload answers is hand-written. A schema
    library cost 18–32 KB gzipped on the client; the API validates everything again.
  - Result: first-load JavaScript is 144.4 KB gzipped against 143.5 KB on catalog pages. The
    editor chunk is 11.5 KB and the canvas chunk 2.9 KB, both loaded after hydration. Lighthouse
    scores 100 in all four categories, with CLS 0.
- **Per-visitor data streams; the rest is cached.** The customizer definition is a
  `"use cache"` read tagged `product:<id>`, so builder edits revalidate it like catalog data. The
  CSRF token, the owner and a reopened design (`?design=`) stream inside a Suspense boundary.
  Work in progress survives a sign-in round trip in `sessionStorage`; it is validated on read and
  reconciled with the live options.
- **Lettering fonts are an allowlist.** Six faces are self-hosted through `next/font`, with no
  preload, so pages that don't use them never fetch them. The font is an option value, not free
  input.
- **Text abuse filter is a first gate only.** Whole-word matching runs after Unicode folding,
  leetspeak mapping, collapsing repeated letters and re-joining spaced-out letters. Names such as
  "Dickens" pass. The list is code for now; an admin-editable list comes with the CP-9 admin
  settings. Every order is still reviewed by the atelier, and the UI says so.
- **Builder scope.** Each image or text option targets one zone in the storefront UI, although
  the data model allows several. Zones are percentages of the mockup with an optional printed
  width in millimetres, which drives the warning that an image is below the template's minimum
  DPI.
- **Login `next` is validated.** Returning to the customizer after sign-in uses a `next`
  parameter. Only same-site paths outside `/account/login` are accepted; anything else goes to
  `/account`.
- **Indexing.** The customizer page is indexable with a self-canonical. Shared design pages are
  not indexed.

**Consequences.**

- Every upload waits for a synchronous scan. The ClamAV container needs about 1 GB of memory and
  about 40 s to load its signatures; until then uploads answer 503.
- Uploads nobody saved remain until the retention sweep (CP-12).
- An unknown or revoked share link answers 200 with a not-found message, not 404: the token is
  looked up per request inside a Suspense boundary, after the static shell has streamed. The
  page is always `noindex, nofollow` and reveals nothing about the design.
