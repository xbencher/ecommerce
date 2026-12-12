# 0017 — Admin modules: staff and invitations, settings, customers, marketing, content, audit

**Context.** CP-9 completes the admin. The brief asks for seven modules: dashboard, customers,
marketing, content and SEO, settings, users and roles, and the audit log. Earlier checkpoints
left three things to it:

- store settings that only the seed could set (ADR 0014, 0016);
- the abuse word list kept in code (ADR 0013);
- new admins enrolling their second factor at first sign-in, with nobody vouching for the
  device (ADR 0010).

The owner scoped CP-9 to all seven modules. Three large items move to CP-12: gift cards (they
touch checkout, payments and GST accounting), sending newsletter campaigns (bulk mail,
bounces, complaints) and shipping zones. Newsletter signup with double opt-in, unsubscribe and
CSV export ships now.

**Decisions.**

- **Admins join by invitation only** (`staff/`, `/accept-invite` in the admin app).
  - An invitation is a single-use, hashed `ADMIN_INVITE` account token, valid 72 hours, sent
    by email. The link carries it in the URL fragment, so it never reaches a server log.
  - Accepting sets the password (with the same strength and breach checks as everywhere) and
    enrols TOTP in one step; the account cannot sign in until both are done. This replaces
    first-sign-in enrolment.
  - Resending or resetting access spends every older invitation: only the newest link works.
  - Resetting someone's access clears their password and second factor, ends their sessions
    and sends a fresh invitation.
- **Guards live in the service, not the screens.**
  - Nobody grants a permission they do not hold, whether by giving someone a role or by
    adding a permission to a role.
  - Nobody changes their own roles, deactivates themselves or resets their own access.
  - The store always keeps an active Super Admin with a usable second factor.
  - The Super Admin role always holds every permission, and system roles cannot be deleted.
  - Every change is audited and takes effect at once: permission caches are dropped and, when
    access shrinks, that person's sessions end.
- **Settings are edited a section at a time** (contact, legal entity, shipping, checkout,
  moderation).
  - Each section is validated with the same model its readers use (checkout, invoices,
    moderation), so any value that saves also works.
  - Saves are versioned: an editor who loaded an older version is refused (409), not silently
    overwritten. Each save is audited with the values before and after.
  - The seller's legal entity, which is printed on invoices, needs `taxes:manage`; the other
    sections need `settings:update`. The GSTIN check digit is verified with the invoice model.
    Payment keys are never editable in the admin.
  - Shipping stays one flat domestic rate with a free-delivery threshold; zones are CP-12.
- **The abuse list becomes store data.** The built-in list in code always applies; the store
  adds its own words in settings. Matching still works on whole normalised words, never
  substrings (ADR 0013).
- **Customers.**
  - Spend and segments are computed from orders and refunds when read, so there are no
    stored counters to drift. Spend is net of successful refunds.
  - The segments are new, first order, repeat, high value, dormant and blocked.
  - Lists page by `(created_at, id)`, never by offset.
  - Staff can edit contact details, add private notes, and block or unblock an account.
    Blocking ends the customer's sessions. All of these are audited.
- **Dashboard.**
  - The figures cover a window of 7, 30 or 90 days ending now, in India time. Each is shown
    against the window before it.
  - Revenue is the GST-inclusive total of orders paid in the window that were not cancelled.
    Refunds are shown beside revenue, never netted silently.
  - The store keeps no analytics cookies, so it cannot count visits. Conversion is defined as
    paid orders per bag started, and is labelled as such.
- **Marketing.**
  - Coupons: once a coupon has been redeemed, its code, type and value are frozen, because
    orders refer to it. Collections and banners are edited the same way as catalog content.
  - Homepage: the layout is saved whole, under an advisory lock and with a version check.
  - Banner images use the same upload checks as product media.
  - Banner schedules are checked by the API when the content is cached, and again by the
    storefront on every request, because the cached copy may be an hour old.
- **Newsletter, with double opt-in.**
  - Signing up needs ticked consent and a passed Turnstile check, and is rate-limited by IP
    and by address.
  - The answer is the same whether or not the address is already on the list, so the form
    cannot reveal who subscribes.
  - Confirm and unsubscribe links are stateless HMAC tokens (`signed_links.py`), signed
    under `ORDER_LINK_SECRET` with their own purpose labels. A token made for one purpose
    is never accepted for another: confirm, unsubscribe or order link. Confirm links last 7
    days; unsubscribe links last two years, so an old email still works.
  - Both links act only when the visitor presses a button, so mail scanners that open links
    cannot subscribe or unsubscribe anyone.
  - An address that has unsubscribed cannot be confirmed again with an old link.
  - CSV exports are capped at 50,000 rows and audited.
- **Content.**
  - CMS pages live under `/pages/…`, journal posts under `/journal/…`; FAQs are grouped by
    topic. Each kind has its own prefix, so content can never shadow a category or product
    URL. The slugs these prefixes use are reserved for categories.
  - Moving a published page adds a permanent redirect. The redirect editor refuses loops,
    redirects to the path itself, and chains.
  - **Bodies are Markdown, stored as source and served as the same typed node tree as
    product copy (`RichNode`), never as HTML.** No HTML from the admin is ever placed into
    a page, so there is no HTML sanitiser to keep correct.
  - The content sitemap leaves out `noindex` pages.
- **Audit log.** The log is append-only. Reads use keyset pages and filters that match the
  table's indexes. Exports are capped and are themselves audited.
- **Email templates stay in code**, versioned and reviewed like any other code, rather than
  being editable in the admin. The settings screen shows each one rendered with sample data,
  in a sandboxed frame with no scripts.

**Consequences.**

- Losing the only Super Admin's authenticator still needs the command-line bootstrap. That
  is deliberate: no web path can grant the top role.
- `ORDER_LINK_SECRET` now signs newsletter links too. Rotating it revokes every order,
  confirm and unsubscribe link at once.
- Gift cards, campaign sending and shipping zones are CP-12. Until campaigns exist,
  confirmed subscribers are exported as CSV for an external tool, which must honour the
  unsubscribe list.
