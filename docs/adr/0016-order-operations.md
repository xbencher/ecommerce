# 0016 — Order operations: state machine, design review, invoices, refunds, email, stock

**Context.** CP-8 runs the atelier after payment. The brief asks for:

- an order state machine;
- a design review queue with proof approval and a print-ready export;
- GST invoices and transactional emails;
- stock deduction and raw-material tracking.

Earlier ADRs deferred three more things to this checkpoint: refunds with four-eyes approval
(ADR 0010, 0014), email verification and password reset (ADR 0010), and the server-drawn proof
(ADR 0013). Money stays integer paise (ADR 0009).

**Decisions.**

- **One state machine, pure and table-driven** (`orders/states.py`).
  - Each move is keyed by source, target and actor (`system` or `staff`). Staff moves name the
    permission they need.
  - Rules about the order's contents sit on top of the moves:
    - customised pieces must pass design review;
    - made-to-order pieces must be produced;
    - ready-stock orders skip production and are picked into quality check by a person.
  - The system alone marks an order paid, starts design review, starts production once every
    proof is approved, and marks it refunded once refunds cover the payment.
  - Cancelling, reworking from quality check and recording a return need a note. Every move is
    written to `order_status_history` and the audit log.
  - Each staff call names the state the admin was looking at (`expected_status`), so a stale
    screen gets 409 and never overwrites someone else's work.
  - The route permission (`orders:read`) is only the first gate; the move's own permission is
    checked again.

- **Design review works on the specification frozen at placement.**
  - When an order is placed, each customised line stores its full production spec in the
    immutable order snapshot: mockups, zones, choices, colour, texture, artwork keys and
    placement, lettering, and the raw materials each piece uses. Later catalog edits never
    change what is made.
  - Payment opens one review per customised line.
  - The worker draws the proof with Pillow, following the customizer's rules:
    - multiply tint;
    - texture at 45%;
    - artwork fitted inside its zone, then scaled, rotated and clipped;
    - lettering fitted to 80% of the zone's height and 90% of its width.

    The fonts are the vendored OFL fonts the storefront uses.

  - The atelier sends a proof with an optional note. The customer approves or asks for changes,
    and their decision names the proof revision they saw, so an older proof can never be
    approved by mistake.
  - Approval of the last proof starts production. That also deducts raw materials; if materials
    are short, the order waits for a person.
  - Rejecting a design tells the customer why. Cancellation and refund then follow the normal
    flow.
  - Rejected: letting staff edit the frozen design. It would put changes to what the customer
    paid for outside the customer's approval. A change request is answered with a message, a
    new proof or a rejection.

- **The print-ready bundle is a ZIP drawn once after approval.**
  - It holds one transparent PNG per zone at 300 DPI (from the zone's size in millimetres, or the
    artwork's own resolution), the approved proof, and a PDF spec sheet. The spec sheet lists the
    choices, placements, lettering, materials, atelier notes and approval time.
  - It is stored in the private bucket and handed out only as a signed link valid for minutes,
    after an `orders:export` check. Each download is audited.
  - A design that cannot be drawn records a stable reason the atelier sees (`artwork_missing`,
    `image_too_large`, `print_too_large`, …) and can be drawn again after the cause is fixed. A
    storage outage leaves the design for the next run.

- **GST tax invoices are numbered without gaps and rebuilt from immutable data.**
  - The invoice is issued when the order ships, in the shipping transaction. Its number comes
    from a per-financial-year counter row locked for the update (`INV/26-27/00001`), so numbers
    have no gaps and no duplicates even under concurrency.
  - The seller (legal name, GSTIN with its check digit verified, registered address) is copied
    onto the invoice row. Later edits to the store's details never change issued invoices.
  - The invoice table is append-only for the app role.
  - The PDF (fpdf2, embedded Inter) is rendered on request from the invoice row and the order's
    frozen figures. It shows the HSN/SAC per line, the CGST+SGST or IGST split, and the amount
    in words in the Indian style. Shipping and gift wrap are one service line, SAC 996812.
  - Outside production every invoice carries a "SPECIMEN - NOT A TAX INVOICE" watermark.
  - Without a valid seller, shipping is refused (`invoicing_unavailable`) rather than issuing an
    invoice that is not compliant.

- **Refunds need two people.**
  - `refunds:initiate` asks for a refund, up to what is still refundable after other requests.
    A different admin with `refunds:approve` approves it. The rule is enforced in code and by a
    database check that the approver is not the requester.
  - Approval commits first, then the refund is sent to Razorpay with our refund id in its notes.
    Before any retry, the provider's refunds for that payment are read back and matched by that
    id, so a lost reply never refunds twice.
  - Webhooks and a worker sync (every 5 minutes) settle refunds. A refund covering the payment
    moves a cancelled or returned order to `refunded`, and the customer is emailed.

- **Transactional email goes through an outbox.**
  - Each email is a row written in the same transaction as the change it reports. A dedupe key
    per business event means a retried event never sends twice.
  - The worker claims rows one at a time (`FOR UPDATE SKIP LOCKED`), renders them with Jinja
    (`.html.j2` autoescaped, `.txt.j2` plain), and sends multipart mail over SMTP.
    `Auto-Submitted: auto-generated` is set.
  - Failures retry after 1, 2, 4 … minutes, up to 6 hours apart and 8 attempts, then the row is
    marked failed. A 5xx reply or a refused recipient fails at once.
  - Sent rows are purged after 30 days and failed rows after 90, because they hold personal
    data.
  - Locally, Mailpit (pinned image) catches everything. Deployed environments must use an
    authenticated, encrypted relay; the worker refuses `SMTP_SECURITY=none` there.

- **Links in emails are made when the email is sent.**
  - **Order links** carry an HMAC-signed token (`ORDER_LINK_SECRET`) holding the order id and an
    expiry 30 days out.
    - The storefront's `/orders/link/<token>` checks it with the API, keeps it in an httpOnly
      cookie scoped to that one order's path, and redirects (`Referrer-Policy: no-referrer`).
    - The cookie lets a guest, or a customer on another device, see that one order and answer
      its proofs. It grants nothing else.
    - Bad, expired or foreign tokens get the same 404 as a missing order.
    - Rotating the secret invalidates links already sent.
  - **Account links** (verify email, reset password) carry a single-use random token. The worker
    mints it in the transaction that marks the email sent, so a token exists only if its email
    went out. Only the SHA-256 hash is stored.
    - Verify links last 48 hours and reset links 1 hour.
    - The token travels in the URL fragment, which browsers never send to a server, so it stays
      out of logs.
    - Confirming an email address needs a click, so a mail scanner that opens the link cannot
      confirm it.
    - A successful reset spends every outstanding reset link and ends every session. It also
      counts as proof of the mailbox, so the address becomes verified.
  - Recovery and signup give the same answer whether or not the account exists, with limits
    per IP and per address. The owner of an existing address is told about a signup attempt at
    most once an hour.

- **Stock is a ledger.**
  - Reservations hold stock at checkout (ADR 0014). Shipping turns the hold into a sale.
    Cancelling releases it, and a return puts the stock back.
  - Production deducts raw materials (`per_piece` × quantity, locked in a fixed order).
  - Staff record receipts, counted adjustments and damage, each with a note. None may leave less
    stock than is held for open orders.
  - When available stock falls to an item's threshold, staff with `inventory:adjust` get one
    low-stock email per dip. The marker resets once stock recovers.

**Consequences.**

- New required secret: `ORDER_LINK_SECRET` (API and worker). The worker also needs SMTP, its
  link base URLs and S3 access.
- Seven new tables (migration 0007), with append-only triggers on review events and invoices.
- Proofs and bundles stay in the private bucket until the retention work in CP-12.
- Carrier tracking is entered by hand; carrier APIs are out of scope.
- GST e-invoicing (IRN) is not implemented. The owner must confirm with a tax adviser whether
  turnover requires it.
