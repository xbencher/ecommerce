import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { OrderSummary } from "@/components/order-summary";
import { StreamedRegion } from "@/components/streamed-region";
import { authConfig } from "@/lib/auth";
import type { Order } from "@/lib/bag";
import { day, money } from "@/lib/format";
import { getOrderPage, ORDER_ID, type OrderPage } from "@/lib/orders";
import { storefrontHref } from "@/lib/routes";

import { OrderStatusPanel } from "./order-status.tsx";
import { ProofReview } from "./proof-review.tsx";

export const metadata: Metadata = { title: "Your order", robots: { index: false, follow: false } };

// The road a paid order travels, for the progress list (cancellations are shown on their own).
const STEPS: readonly { readonly status: Order["status"]; readonly label: string }[] = [
  { status: "paid", label: "Order confirmed" },
  { status: "design_review", label: "Design approved" },
  { status: "in_production", label: "Being made" },
  { status: "quality_check", label: "Final checks" },
  { status: "shipped", label: "Shipped" },
  { status: "delivered", label: "Delivered" },
];

function Progress({ page }: { readonly page: OrderPage }): ReactNode {
  const reached = new Map(page.timeline.map((entry) => [entry.status, entry.at]));
  const customised = page.designs.length > 0;
  const steps = STEPS.filter((step) => customised || step.status !== "design_review");
  return (
    <ol className="grid gap-3 sm:grid-cols-3" aria-label="Progress">
      {steps.map((step) => {
        // "Design approved" is reached when production starts.
        const at =
          step.status === "design_review" ? reached.get("in_production") : reached.get(step.status);
        return (
          <li
            key={step.status}
            className={`border-t-2 pt-2 ${at === undefined ? "border-border text-fg-muted" : "border-current"}`}
          >
            <span className="block">{step.label}</span>
            {at === undefined ? null : <span className="text-sm text-fg-muted">{day(at)}</span>}
          </li>
        );
      })}
    </ol>
  );
}

function Shipment({ page }: { readonly page: OrderPage }): ReactNode {
  const shipment = page.shipment;
  if (shipment === null) return null;
  return (
    <section aria-labelledby="tracking" className="flex flex-col gap-2">
      <h2 id="tracking" className="text-2xl">
        Tracking
      </h2>
      <p>
        {shipment.carrier} · {shipment.tracking_number}
      </p>
      <p className="text-sm text-fg-muted">
        Shipped {day(shipment.shipped_at)}
        {shipment.delivered_at === null ? "" : ` · delivered ${day(shipment.delivered_at)}`}
      </p>
      {shipment.tracking_url === null ? null : (
        <a
          href={shipment.tracking_url}
          rel="noopener noreferrer"
          target="_blank"
          className="underline underline-offset-4"
        >
          Track with {shipment.carrier}
        </a>
      )}
    </section>
  );
}

const HEADLINES: Partial<Record<Order["status"], string>> = {
  pending_payment: "Awaiting payment",
  paid: "Thank you — your order is confirmed",
  design_review: "Your design is with our atelier",
  in_production: "Being made",
  quality_check: "Final checks",
  shipped: "On its way",
  delivered: "Delivered",
  cancelled: "Cancelled",
  returned: "Returned",
  refunded: "Refunded",
};

function Address({ address }: { readonly address: Order["shipping_address"] }): ReactNode {
  const lines = [
    address["full_name"],
    address["line1"],
    address["line2"],
    address["landmark"],
    [address["city"], address["postal_code"]].filter(Boolean).join(" "),
    address["state"],
  ].filter((value): value is string => typeof value === "string" && value !== "");
  return (
    <address className="flex flex-col not-italic">
      {lines.map((value) => (
        <span key={value}>{value}</span>
      ))}
    </address>
  );
}

interface OrderProps {
  readonly params: Promise<{ order: string }>;
}

async function OrderContent({ params }: OrderProps): Promise<ReactNode> {
  const { order: orderId } = await params;
  if (!ORDER_ID.test(orderId)) notFound();
  const page = await getOrderPage(orderId);
  if (page === null) notFound();
  const { order } = page;
  const csrf = await csrfToken(authConfig);
  const { totals } = order;
  return (
    <>
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Order {order.number}</p>
        <h1 className="text-4xl sm:text-5xl">{HEADLINES[order.status] ?? "Your order"}</h1>
        <p className="text-fg-muted">
          Placed {day(order.placed_at ?? order.created_at)} · confirmation to {order.email}
        </p>
      </header>
      <OrderStatusPanel
        orderId={order.id}
        status={order.status}
        paymentStatus={order.payment_status}
        paymentDueAt={order.payment_due_at}
        csrf={csrf}
      />
      {order.status === "pending_payment" || order.status === "cancelled" ? null : (
        <Progress page={page} />
      )}
      {page.designs.length === 0 ? null : (
        <section aria-labelledby="designs" className="flex flex-col gap-4">
          <h2 id="designs" className="text-2xl">
            Your designs
          </h2>
          {page.designs.map((review) => (
            <ProofReview key={review.id} orderId={order.id} review={review} csrf={csrf} />
          ))}
        </section>
      )}
      <div className="grid gap-10 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-labelledby="pieces" className="flex flex-col gap-4">
          <h2 id="pieces" className="text-2xl">
            Pieces
          </h2>
          <ul className="flex flex-col border-t border-border">
            {order.items.map((item) => (
              <li
                key={`${item.sku}:${item.design_id ?? ""}`}
                className="flex flex-col gap-1 border-b border-border py-4"
              >
                <div className="flex justify-between gap-4">
                  {item.product_path === null ? (
                    <span>{item.product_name}</span>
                  ) : (
                    <Link href={storefrontHref(item.product_path)} className="text-fg">
                      {item.product_name}
                    </Link>
                  )}
                  <span className="tabular-nums">
                    {money(item.line_total_minor, totals.currency)}
                  </span>
                </div>
                <p className="text-sm text-fg-muted">
                  {[
                    item.variant_label,
                    `${String(item.quantity)} × ${money(item.unit_price_minor, totals.currency)}`,
                    item.gift_wrap ? "Gift wrapped" : "",
                  ]
                    .filter((part) => part !== "")
                    .join(" · ")}
                </p>
                {item.design_lines.length === 0 ? null : (
                  <ul className="text-sm text-fg-muted">
                    {item.design_lines.map((label) => (
                      <li key={label}>{label}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </section>
        <aside className="flex flex-col gap-8">
          <section aria-labelledby="total" className="flex flex-col gap-4">
            <h2 id="total" className="text-2xl">
              Total
            </h2>
            <OrderSummary
              totals={totals}
              delivery={order.delivery}
              couponCode={order.coupon_code}
            />
          </section>
          <section aria-labelledby="delivery" className="flex flex-col gap-2">
            <h2 id="delivery" className="text-2xl">
              Delivering to
            </h2>
            <Address address={order.shipping_address} />
          </section>
          <Shipment page={page} />
          {page.invoice === null ? null : (
            <section aria-labelledby="invoice" className="flex flex-col gap-2">
              <h2 id="invoice" className="text-2xl">
                Tax invoice
              </h2>
              <a
                href={`/orders/${order.id}/invoice`}
                className="underline underline-offset-4"
                download
              >
                Download invoice {page.invoice.number} (PDF)
              </a>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}

export default function OrderPage(props: OrderProps): ReactNode {
  return (
    <main id="main" className="mx-auto max-w-4xl px-6 pt-6 pb-10 sm:pb-14">
      <StreamedRegion label="Loading your order">
        <div className="flex flex-col gap-10">
          <OrderContent params={props.params} />
        </div>
      </StreamedRegion>
    </main>
  );
}
