# 0014 — Cart, checkout and payments: server pricing, GST, idempotent orders, Razorpay

**Context.** CP-7 turns the catalog and the customizer into a shop. Shoppers can fill a bag as a
guest or signed in, apply a code, choose gift wrapping, see GST and delivery dates, and pay with
Razorpay (cards, UPI, netbanking, wallets). The brief requires:

- never trusting prices, discounts or stock sent by the client;
- Turnstile and rate limits on checkout;
- webhook signature checks, idempotency keys, replay protection and an order state machine;
- a `PaymentProvider` interface so Stripe can follow.

Money is integer paise throughout (ADR 0009).

**Decisions.**

- **The bag lives in Postgres and is re-priced on every read.**
  - A bag belongs to the signed-in customer or to the guest session of ADR 0013 (the API stores
    only the token's hash). It holds at most 30 lines and 20 of each line, and lapses after 30
    days without activity.
  - Lines store only what was chosen: variant, design, quantity, gift wrap and gift note.
  - Every read prices the bag from live data: variant price, the design's server quote, stock,
    the coupon, shipping and GST. A line that can no longer be bought stays in the bag with a
    reason ("Sold out", "Only 2 left", "no longer available"), and checkout is refused until the
    shopper fixes it.
  - Redis caches only the header count, for an hour, and every change deletes it.
  - At sign-in, the guest bag merges into the account's bag (quantities add up to the cap of 20;
    lines past the 30-line limit are left out), and the
    guest's orders join the account. This happens before the guest cookie is dropped, alongside
    the claim of guest designs.
  - Rejected: a Redis-only bag. It loses bags on eviction, cannot be merged or locked inside the
    order transaction, and would still need Postgres for orders.

- **Coupons are checked twice: when applied and when the order is placed.**
  - Rules: active window, currency, minimum spend (the message names the amount), product or
    category scope, total and per-customer limits, and first-order-only.
  - Unknown rule keys make the code unusable rather than wider than intended.
  - Percentage discounts round down. Fixed discounts never exceed what they apply to.
    `max_discount` caps both.
  - Per-customer and first-order checks need to know who the customer is. For a guest that is the
    email at checkout, so those checks run there.
  - At placement the coupon row is locked `FOR UPDATE` and a redemption is written in the same
    transaction, so two shoppers cannot both take its last use. Cancelling an unpaid order
    deletes its redemption.

- **GST is included in prices and split by place of supply.**
  - The tax inside an amount is `round_half_up(gross × rate / (10000 + rate))`, per line at the
    product's rate, after that line's share of the discount.
  - The order discount is spread across lines by largest remainder, so the shares add up exactly.
  - Shipping and gift wrapping are taxed at the highest rate in the bag. This is the common
    reading for composite supplies; it is a setting to confirm with a tax adviser (existing risk
    "Demo GST rates").
  - The place of supply is the delivery state. If it is the store's state the tax is CGST + SGST,
    with an odd paisa going to SGST; otherwise it is IGST.
  - The database enforces that the split adds up to the tax and that only one kind is used.

- **Store settings fail closed.** These come from the `settings` table, seeded until the admin
  settings screens arrive in CP-9:
  - the store's GST state;
  - flat shipping with a free-over threshold and a transit window;
  - the gift-wrap price per piece;
  - the payment window (10–120 minutes).

  If any setting is missing or invalid, the cart and checkout answer 503 `checkout_unavailable`
  rather than guess. Delivery dates in the customizer now use the same transit window.

- **Placing an order is one transaction, and it is idempotent.**
  - `POST /checkout` requires an `Idempotency-Key` header (16–64 URL-safe characters). The API
    stores a SHA-256 of owner + key, with a unique constraint. A repeated or doubled submit
    returns the existing order; it never creates a second one. The browser keeps one key per
    attempt in `sessionStorage` and starts a new one only after the API has refused the attempt
    or the order is paid.
  - Before anything is written, the API checks the Turnstile token (action `checkout`), rate
    limits (10 per 10 minutes per owner, 30 per IP) and that payments are configured. Without a
    payment provider it answers 503 and writes nothing.
  - Inside the transaction, the API:
    1. locks the bag;
    2. re-prices it;
    3. compares the total with `expected_total_minor`, the total the shopper was shown, and
       refuses with `price_changed` rather than charging a different amount;
    4. locks stock rows in id order (no deadlocks);
    5. holds stock (`reserved`, recorded in the stock ledger);
    6. writes the order, an immutable snapshot of its items, its status history, the coupon
       redemption and an audit entry.
  - An order item records what was sold: name, SKU, variant label, design name and lines, unit
    price, discount share, taxable value and tax. Items cannot be changed afterwards (trigger
    plus revoked `UPDATE`).
  - The bag is emptied of the bought lines only when payment succeeds. Until then the shopper
    can return to it.

- **Razorpay through a provider interface, confirmed from Razorpay's records.**
  - `PaymentGateway` is a protocol covering: create an order, list an order's payments, capture,
    verify a checkout signature, verify and parse a webhook. Razorpay is the first
    implementation, a small hand-written client on the shared HTTP client rather than the SDK,
    so timeouts, redirects and logging stay under our control. Stripe can implement the same
    protocol.
  - The Razorpay order is opened after the database commit. If Razorpay is unreachable the order
    stays pending, and the shopper can retry payment from the order page.
  - The browser's success callback carries Razorpay's checkout signature,
    `HMAC(key_secret, order_id|payment_id)`. The API checks it in constant time, then reads the
    payment back from Razorpay. An order becomes paid only if Razorpay reports a captured
    payment of exactly the order's amount and currency. Authorized payments are captured by us.
    A mismatch is logged and refused.
  - Webhooks are verified with `HMAC(webhook_secret, raw body)` from `X-Razorpay-Signature`.
    Each event is recorded once in `webhook_events`, keyed by `X-Razorpay-Event-Id` (or the
    body's hash), so a replay is acknowledged and ignored. That table is append-only (trigger
    plus revoked `UPDATE`/`DELETE`). Bodies are capped at 256 KB.
  - The storefront relays webhooks at `/api/webhooks/razorpay`, byte for byte, to the API,
    which is not exposed to the internet. The relay parses nothing and trusts nothing.
  - Payment keys are all-or-none. They are required outside local environments, secrets must be
    at least 16 characters, and production refuses `rzp_test_` keys.

- **Unpaid orders expire.** A worker job runs every minute. It asks Razorpay about each pending
  order past its deadline before giving up on it: money that arrived without a webhook still
  marks the order paid. If Razorpay cannot be reached, the order waits for the next run.
  Otherwise the order is cancelled, its stock is released (with a ledger entry) and its coupon
  use is returned. Money arriving for a cancelled order is recorded and audited as
  `payment.after_cancellation` for a refund (refunds arrive with CP-8).

- **Storefront.**
  - Bag, checkout and order pages are private (`noindex`) and stream their per-visitor part
    under a heading that is in the static shell. The streamed region reserves the viewport
    height, so nothing visible moves (CLS 0).
  - Product pages stay cached. Their buy box is the same form in the shell and in the streamed
    part, and only becomes active when the visitor's CSRF token arrives. Stock is checked when a
    piece is added, not shown on the cached page.
  - "Add to bag" in the customizer saves the design (for guests too, kept with the session) and
    adds it as a line the API prices from the design.
  - Razorpay Checkout (`checkout.js`) loads only when the shopper pays. Turnstile now loads through
    a small loader instead of `next/script`. Checkout's first-load JavaScript is under the
    150 KB budget.
  - Razorpay's bank and 3-D Secure steps use pop-ups that report back to the opener, so
    `/checkout` and `/orders/:order` send `Cross-Origin-Opener-Policy: same-origin-allow-popups`.
    Every other page keeps `same-origin`.
  - The web container's root filesystem is read-only, so Next keeps regenerated pages in memory
    (`isrFlushToDisk: false`) instead of failing to write them under `.next/server`.

**Consequences.**

- The CSP in CP-11 must allow Razorpay Checkout (`checkout.razorpay.com` scripts and frames,
  `api.razorpay.com` frames and connections) on the checkout and order pages, as well as
  Turnstile (`challenges.cloudflare.com`).
- Paid-after-cancel orders need a manual refund until CP-8 adds refunds.
- Shipping is one flat domestic rate with a free-over threshold. Zones and carrier rates are later
  work. International delivery is not offered (`country_code` is `IN`).
- Stock is held for the payment window (30 minutes by default). A shopper who abandons payment
  keeps pieces from others for that long. This is bounded by the checkout rate limits.
- Local stacks without Razorpay test keys can browse, fill the bag and see GST, but checkout
  answers "We can't take payments right now".
