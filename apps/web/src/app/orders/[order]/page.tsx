import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { OrderSummary } from "@/components/order-summary";
import { StreamedRegion } from "@/components/streamed-region";
import { authConfig } from "@/lib/auth";
import { getOrder, type Order } from "@/lib/bag";
import { day, money } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

import { OrderStatusPanel } from "./order-status.tsx";

export const metadata: Metadata = { title: "Your order", robots: { index: false, follow: false } };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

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
  if (!UUID.test(orderId)) notFound();
  const order = await getOrder(orderId);
  if (order === null) notFound();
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
        </aside>
      </div>
    </>
  );
}

export default function OrderPage(props: OrderProps): ReactNode {
  return (
    <main id="main" className="mx-auto max-w-4xl px-6 py-10 sm:py-14">
      <StreamedRegion label="Loading your order">
        <div className="flex flex-col gap-10">
          <OrderContent params={props.params} />
        </div>
      </StreamedRegion>
    </main>
  );
}
