# 0018 — Customer account: orders, addresses, wishlist, reviews

**Context.** CP-10 completes the customer account. The brief asks for orders, tracking, saved
designs, addresses, a wishlist and reviews. Several parts already existed:

- the order page with timeline, proofs, tracking and invoice (CP-8, ADR 0016);
- saved designs and their share links (CP-6, ADR 0013);
- the `addresses`, `wishlists` and `reviews` tables from the CP-2 schema.

What was missing was the customer's own API for them, the account pages, review moderation,
and the product page parts.

**Decisions.**

- **One module, `account/`, for the customer's own data**, under `/account/…`.
  - Every route needs a signed-in customer and is rate-limited per account: reads 300/min,
    writes 60/min, reviews 20/hour.
  - Another customer's address or review answers 404, never 403, so ids reveal nothing.
  - The storefront never caches these reads; the API decides what belongs to whom.
- **Order history** lists the customer's own orders newest first, in keyset pages of 20. Each
  order opens the existing order page, which already shows progress and tracking.
- **Saved addresses use the checkout's own address model.** A saved address is validated
  exactly as at checkout (Indian mobile number, PIN code, GST state code), so it is always one
  checkout accepts.
  - At most 20 per account. The first address becomes the default for delivery and billing.
  - One default of each kind: the service clears the others, and a partial unique index
    backs this up.
  - Addresses are soft-deleted. Changes are audited as _that_ an address changed, never the
    address itself, so the audit log does not collect where people live.
  - Checkout fills in the default delivery address. The totals are quoted for its state on
    the server, so the form opens with the right shipping and GST.
- **Wishlist:** up to 100 pieces. Only pieces on sale can be added; pieces taken off sale
  later drop out of the list instead of showing as broken cards. Saving twice is not an error.
  The button on the product page is streamed per visitor into the cached page; signed-out
  visitors are sent to sign in and brought back.
- **Reviews: verified purchase only, and moderated.**
  - A customer can review a piece once it has been delivered to them; a later return or
    refund does not take that away. One review per piece per customer (a unique constraint).
  - The text goes through the same abuse filter as custom lettering, including the store's
    own words, before it is stored.
  - New and edited reviews wait for a moderator (`reviews:moderate`). An edit takes a
    published review off the page until it is read again.
  - A moderator's decision names the version they read; a review edited since gets 409.
    Decisions are audited.
  - The public list shows a first name and last initial ("Asha R."), never the full name or
    email. It is cached under the product's tag, so the page updates as soon as a moderator
    acts. The product page shows the average, the spread of stars and the ten most recent
    reviews, and its structured data keeps the approved-only `aggregateRating`.
  - The public route is `/catalog/product-reviews/{id}`, so it can never collide with the
    catalog's `/catalog/products/{category}/{slug}`.
- **The account hub** links to orders, designs, addresses, wishlist, reviews and security, and
  shows the three most recent orders. Saved designs moved to their own page, with delete.

**Consequences.**

- Reviews show only the ten most recent on the product page. A full paged list can follow if
  stores collect many reviews.
- Orders placed as a guest are not attached to an account created later with the same email.
  Attaching them needs proof that the person controls that email (a verified address), and is
  left for a later change.
- Moderators see the reviewer's email, to follow up on a review; the storefront never shows
  it.
