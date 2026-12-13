import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import {
  MOVE_LABEL,
  ORDER_STATUS,
  REFUND_STATUS,
  REVIEW_STATUS,
  rupees,
  when,
} from "@/lib/operations";

import {
  approveCardRestore,
  approveRefund,
  changeStatus,
  rejectCardRestore,
  rejectRefund,
  requestCardRestore,
  requestRefund,
  shipOrder,
} from "../actions.ts";

export const metadata: Metadata = { title: "Order" };

type Order = Schemas["OrderDetail"];
type OrderGiftCard = Schemas["OrderGiftCardOut"];

const RESTORE_STATUS: Record<Schemas["GiftCardRestoreStatus"], string> = {
  requested: "Awaiting approval",
  approved: "Credited to the card",
  rejected: "Rejected",
};

function Hidden({ values }: { readonly values: Readonly<Record<string, string>> }): ReactNode {
  return Object.entries(values).map(([name, value]) => (
    <input key={name} type="hidden" name={name} value={value} />
  ));
}

function Address({
  value,
}: {
  readonly value: Readonly<Record<string, string | null>>;
}): ReactNode {
  const lines = [
    value["full_name"],
    value["phone"],
    value["line1"],
    value["line2"],
    value["landmark"],
    [value["city"], value["postal_code"]].filter(Boolean).join(" "),
    value["state_code"] === undefined ? null : `State code ${String(value["state_code"])}`,
  ].filter((line): line is string => typeof line === "string" && line !== "");
  return (
    <address className="flex flex-col not-italic">
      {lines.map((line) => (
        <span key={line}>{line}</span>
      ))}
    </address>
  );
}

function Totals({ order }: { readonly order: Order }): ReactNode {
  const rows: [string, number][] = [
    ["Subtotal", order.subtotal_minor],
    ["Discount", -order.discount_minor],
    ["Shipping", order.shipping_minor],
    ["Gift wrap", order.gift_wrap_minor],
    ["Total (incl. GST)", order.total_minor],
    ...(order.gift_card_minor > 0
      ? ([
          ["Paid by gift card", -order.gift_card_minor],
          ["Paid by card / UPI", order.total_minor - order.gift_card_minor],
        ] satisfies [string, number][])
      : []),
  ];
  const tax: [string, number][] =
    order.igst_minor > 0
      ? [["IGST", order.igst_minor]]
      : [
          ["CGST", order.cgst_minor],
          ["SGST", order.sgst_minor],
        ];
  return (
    <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1">
      {[...rows, ...tax].map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-fg-muted">{label}</dt>
          <dd className="text-right tabular-nums">{rupees(value, order.currency)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Moves({ order, csrf }: { readonly order: Order; readonly csrf: string }): ReactNode {
  if (order.actions.length === 0) return null;
  return (
    <div className="flex flex-col gap-6">
      {order.actions.map((move) => (
        <ActionForm
          key={move.target}
          action={changeStatus}
          csrf={csrf}
          submitLabel={MOVE_LABEL[move.target] ?? ORDER_STATUS[move.target]}
          variant={move.target === "cancelled" ? "secondary" : "primary"}
          {...(move.target === "cancelled"
            ? {
                confirm:
                  "Cancel this order? Its stock is released. Refunds are requested separately.",
              }
            : {})}
        >
          <Hidden
            values={{ order_id: order.id, target: move.target, expected_status: order.status }}
          />
          {move.note_required ? (
            <Textarea
              label={`Note (required) — ${MOVE_LABEL[move.target] ?? ORDER_STATUS[move.target]}`}
              name="note"
              rows={2}
              maxLength={500}
              required
            />
          ) : null}
        </ActionForm>
      ))}
    </div>
  );
}

function Refunds({
  order,
  csrf,
  canInitiate,
}: {
  readonly order: Order;
  readonly csrf: string;
  readonly canInitiate: boolean;
}): ReactNode {
  return (
    <Section
      id="refunds"
      title="Refunds"
      description={`${rupees(order.refundable_minor, order.currency)} can still be refunded. A refund needs a second person to approve it.`}
    >
      {order.refunds.length === 0 ? (
        <p className="text-fg-muted">No refunds.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {order.refunds.map((refund) => (
            <li key={refund.id} className="flex flex-col gap-3 py-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="tabular-nums">{rupees(refund.amount_minor, refund.currency)}</span>
                <Badge tone={refund.status === "failed" ? "sale" : "neutral"}>
                  {REFUND_STATUS[refund.status]}
                </Badge>
              </div>
              <p className="text-sm text-fg-muted">
                {refund.reason} — asked by {refund.requested_by}, {when(refund.created_at)}
                {refund.approved_by === null ? "" : `; decided by ${refund.approved_by}`}
              </p>
              {refund.failure_reason === null ? null : (
                <p className="text-sm text-error">{refund.failure_reason}</p>
              )}
              {refund.can_decide ? (
                <div className="grid gap-6 md:grid-cols-2">
                  <ActionForm action={approveRefund} csrf={csrf} submitLabel="Approve and send">
                    <Hidden values={{ order_id: order.id, refund_id: refund.id }} />
                    <Input label="Note (optional)" name="note" maxLength={500} />
                  </ActionForm>
                  <ActionForm
                    action={rejectRefund}
                    csrf={csrf}
                    submitLabel="Reject"
                    variant="secondary"
                  >
                    <Hidden values={{ order_id: order.id, refund_id: refund.id }} />
                    <Input label="Reason" name="note" minLength={5} maxLength={500} required />
                  </ActionForm>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {canInitiate && order.refundable_minor > 0 ? (
        <ActionForm
          action={requestRefund}
          csrf={csrf}
          submitLabel="Request refund"
          variant="secondary"
          resetOnSuccess
        >
          <Hidden values={{ order_id: order.id }} />
          <Input label="Amount (₹)" name="amount" inputMode="decimal" required />
          <Input label="Reason" name="reason" minLength={5} maxLength={500} required />
        </ActionForm>
      ) : null}
    </Section>
  );
}

function GiftCard({
  order,
  card,
  csrf,
  canInitiate,
}: {
  readonly order: Order;
  readonly card: OrderGiftCard;
  readonly csrf: string;
  readonly canInitiate: boolean;
}): ReactNode {
  return (
    <Section
      id="gift-card"
      title="Gift card"
      description={`${rupees(card.paid_minor, card.currency)} was paid with gift card …${card.code_last4 ?? ""}. ${rupees(card.restorable_minor, card.currency)} can still go back to the card; a second person must approve it.`}
    >
      {card.gift_card_id === null ? null : (
        <Link href={`/marketing/gift-cards/${card.gift_card_id}`} className="text-sm">
          Open the card&apos;s ledger
        </Link>
      )}
      {card.restores.length === 0 ? null : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {card.restores.map((restore) => (
            <li key={restore.id} className="flex flex-col gap-3 py-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="tabular-nums">{rupees(restore.amount_minor, card.currency)}</span>
                <Badge>{RESTORE_STATUS[restore.status]}</Badge>
              </div>
              <p className="text-sm text-fg-muted">
                {restore.reason} — asked by {restore.requested_by}, {when(restore.created_at)}
                {restore.decided_by === null ? "" : `; decided by ${restore.decided_by}`}
                {restore.decision_note === null ? "" : ` (${restore.decision_note})`}
              </p>
              {restore.can_decide ? (
                <div className="grid gap-6 md:grid-cols-2">
                  <ActionForm
                    action={approveCardRestore}
                    csrf={csrf}
                    submitLabel="Approve and credit the card"
                  >
                    <Hidden values={{ order_id: order.id, restore_id: restore.id }} />
                    <Input label="Note (optional)" name="note" maxLength={300} />
                  </ActionForm>
                  <ActionForm
                    action={rejectCardRestore}
                    csrf={csrf}
                    submitLabel="Reject"
                    variant="secondary"
                  >
                    <Hidden values={{ order_id: order.id, restore_id: restore.id }} />
                    <Input label="Reason" name="note" minLength={5} maxLength={300} required />
                  </ActionForm>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {canInitiate && card.restorable_minor > 0 ? (
        <ActionForm
          action={requestCardRestore}
          csrf={csrf}
          submitLabel="Request refund to the gift card"
          variant="secondary"
          resetOnSuccess
        >
          <Hidden values={{ order_id: order.id }} />
          <Input label="Amount (₹)" name="amount" inputMode="decimal" required />
          <Input label="Reason" name="reason" minLength={5} maxLength={300} required />
        </ActionForm>
      ) : null}
    </Section>
  );
}

export default async function OrderPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  const profile = await requirePermission("orders:read");
  const { id } = await params;
  const order = await must(
    (await adminApi()).GET("/admin/orders/{order_id}", {
      params: { path: { order_id: id } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  const card =
    order.gift_card_minor > 0
      ? await must(
          (await adminApi()).GET("/admin/orders/{order_id}/gift-card", {
            params: { path: { order_id: order.id } },
          }),
        )
      : null;
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={
          <Link href="/orders" className="text-fg-muted">
            ← Orders
          </Link>
        }
        title={`Order #${String(order.number)}`}
        description={`${order.customer_name} · ${order.email}${order.phone === null ? "" : ` · ${order.phone}`} · placed ${when(order.placed_at ?? order.created_at)}`}
        actions={<Badge tone="accent">{ORDER_STATUS[order.status]}</Badge>}
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-10">
          <Section id="pieces" title="Pieces">
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {order.items.map((item) => (
                <li key={item.id} className="flex flex-col gap-1 py-4">
                  <div className="flex justify-between gap-4">
                    <span>
                      {item.product_name} · {item.variant_label}
                    </span>
                    <span className="tabular-nums">
                      {rupees(item.line_total_minor, order.currency)}
                    </span>
                  </div>
                  <p className="text-sm text-fg-muted">
                    {item.sku} · {item.quantity} × {rupees(item.unit_price_minor, order.currency)}
                    {item.ready_stock_units > 0
                      ? ` · ${String(item.ready_stock_units)} from stock`
                      : ""}
                    {item.gift_wrap ? " · gift wrap" : ""}
                  </p>
                  {item.design_lines.map((line) => (
                    <p key={line} className="text-sm">
                      {line}
                    </p>
                  ))}
                  {item.gift_message === null ? null : (
                    <p className="text-sm italic">Gift message: {item.gift_message}</p>
                  )}
                </li>
              ))}
            </ul>
          </Section>
          {order.reviews.length === 0 ? null : (
            <Section id="designs" title="Designs">
              <ul className="flex flex-col gap-2">
                {order.reviews.map((review) => (
                  <li key={review.id} className="flex flex-wrap justify-between gap-2">
                    <Link href={`/designs/${review.id}`}>{review.product_name}</Link>
                    <Badge tone={review.render_error === null ? "neutral" : "sale"}>
                      {review.render_error === null
                        ? REVIEW_STATUS[review.status]
                        : "Could not draw the proof"}
                    </Badge>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <Section id="history" title="History">
            <ol className="flex flex-col gap-3">
              {order.history.map((entry) => (
                <li key={`${entry.created_at}:${entry.to_status}`} className="flex flex-col">
                  <span>
                    {ORDER_STATUS[entry.to_status]}
                    <span className="text-fg-muted">
                      {" "}
                      · {when(entry.created_at)}
                      {entry.actor_name === null ? "" : ` · ${entry.actor_name}`}
                    </span>
                  </span>
                  {entry.note === null ? null : (
                    <span className="text-sm text-fg-muted">{entry.note}</span>
                  )}
                </li>
              ))}
            </ol>
          </Section>
          <Refunds order={order} csrf={csrf} canInitiate={can(profile, "refunds:initiate")} />
          {card === null ? null : (
            <GiftCard
              order={order}
              card={card}
              csrf={csrf}
              canInitiate={can(profile, "refunds:initiate")}
            />
          )}
        </div>
        <aside className="flex flex-col gap-10">
          <Section id="next" title="Next step">
            <Moves order={order} csrf={csrf} />
            {order.can_ship ? (
              <ActionForm action={shipOrder} csrf={csrf} submitLabel="Ship and issue invoice">
                <Hidden values={{ order_id: order.id, expected_status: order.status }} />
                <Input label="Carrier" name="carrier" maxLength={60} required />
                <Input label="Tracking number" name="tracking_number" maxLength={60} required />
                <Input
                  label="Tracking link (https)"
                  name="tracking_url"
                  type="url"
                  maxLength={500}
                />
              </ActionForm>
            ) : null}
            {order.actions.length === 0 && !order.can_ship ? (
              <p className="text-fg-muted">Nothing for you to do on this order right now.</p>
            ) : null}
          </Section>
          <Section id="money" title="Money">
            <Totals order={order} />
            {order.coupon_code === null ? null : (
              <p className="text-sm text-fg-muted">Coupon {order.coupon_code}</p>
            )}
            <ul className="flex flex-col gap-1 text-sm">
              {order.payments.map((payment) => (
                <li key={payment.id}>
                  {rupees(payment.amount_minor, order.currency)} · {payment.status}
                  {payment.method === null ? "" : ` · ${payment.method}`}
                  {payment.provider_payment_id === null ? "" : ` · ${payment.provider_payment_id}`}
                </li>
              ))}
            </ul>
          </Section>
          {order.shipment === null ? null : (
            <Section id="shipment" title="Shipment">
              <p>
                {order.shipment.carrier} · {order.shipment.tracking_number}
              </p>
              <p className="text-sm text-fg-muted">Shipped {when(order.shipment.shipped_at)}</p>
            </Section>
          )}
          {order.invoice === null ? null : (
            <Section id="invoice" title="Tax invoice">
              {can(profile, "orders:invoice") ? (
                <a href={`/orders/${order.id}/invoice`} download>
                  {order.invoice.number} (PDF)
                </a>
              ) : (
                <p>{order.invoice.number}</p>
              )}
            </Section>
          )}
          <Section id="ship-to" title="Ship to">
            <Address value={order.shipping_address} />
            <p className="text-sm text-fg-muted">Place of supply {order.place_of_supply}</p>
          </Section>
        </aside>
      </div>
    </main>
  );
}
