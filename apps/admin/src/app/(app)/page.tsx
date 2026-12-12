import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, adminProfile, can, must, type Schemas } from "@/lib/admin-api";
import { first, rupees } from "@/lib/operations";

export const metadata: Metadata = { title: "Dashboard" };

const WINDOWS: readonly Schemas["Window"][] = [7, 30, 90];
const daysSchema = z.coerce
  .number()
  .pipe(z.union([z.literal(7), z.literal(30), z.literal(90)]))
  .catch(30);
const DAY = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/** Change against the window before, as text a screen reader can read too. */
function change(figure: Schemas["Figure"]): string {
  if (figure.previous === 0) return figure.value === 0 ? "no change" : "new this period";
  const percent = Math.round(((figure.value - figure.previous) / figure.previous) * 100);
  if (percent === 0) return "no change";
  return `${percent > 0 ? "up" : "down"} ${String(Math.abs(percent))}% on the period before`;
}

function percent(bps: number): string {
  return `${(bps / 100).toFixed(1)}%`;
}

function Tile({ label, value, note }: { label: string; value: string; note: string }): ReactNode {
  return (
    <div className="flex flex-col gap-1 border border-border px-5 py-4">
      <dt className="label-caps text-fg-muted">{label}</dt>
      <dd className="text-3xl tabular-nums">{value}</dd>
      <dd className="text-sm text-fg-muted">{note}</dd>
    </div>
  );
}

export default async function DashboardPage({ searchParams }: Props): Promise<ReactNode> {
  const profile = await adminProfile();
  if (!can(profile, "dashboard:read")) {
    return (
      <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
        <PageHeader
          title={`Welcome, ${profile.full_name}`}
          description="Choose a section above. Your devices and access are under Account."
        />
      </main>
    );
  }
  const days = daysSchema.parse(first((await searchParams)["days"]));
  const data = await must(
    (await adminApi()).GET("/admin/dashboard", { params: { query: { days } } }),
  );
  const best = Math.max(1, ...data.series.map((point) => point.revenue_minor));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Dashboard"
        description={`Paid orders in the last ${String(days)} days, against the ${String(days)} days before.`}
        actions={
          <nav aria-label="Period" className="flex gap-4">
            {WINDOWS.map((window) => (
              <Link
                key={window}
                href={`/?days=${String(window)}`}
                aria-current={window === days ? "page" : undefined}
                className={window === days ? "font-medium underline" : "text-fg-muted"}
              >
                {window} days
              </Link>
            ))}
          </nav>
        }
      />
      <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Tile
          label="Revenue"
          value={rupees(data.revenue_minor.value, data.currency)}
          note={change(data.revenue_minor)}
        />
        <Tile label="Orders" value={String(data.orders.value)} note={change(data.orders)} />
        <Tile
          label="Average order"
          value={rupees(data.average_order_minor.value, data.currency)}
          note={change(data.average_order_minor)}
        />
        <Tile
          label="Bag to order"
          value={percent(data.bag_conversion_bps.value)}
          note={`was ${percent(data.bag_conversion_bps.previous)}`}
        />
        <Tile
          label="Refunded"
          value={rupees(data.refunds_minor.value, data.currency)}
          note={change(data.refunds_minor)}
        />
      </dl>

      <Section id="work" title="Waiting on the atelier">
        <ul className="flex flex-wrap gap-x-10 gap-y-3">
          <li>
            <Link href="/designs?status=awaiting_review">
              {data.awaiting_review} design(s) to review
            </Link>
          </li>
          <li>
            <Link href="/designs?status=changes_requested">
              {data.changes_requested} with changes requested
            </Link>
          </li>
          <li>
            <Link href="/orders?status=paid">
              {data.orders_to_dispatch} order(s) to make or ship
            </Link>
          </li>
        </ul>
      </Section>

      <div className="grid gap-10 lg:grid-cols-2">
        <Section id="daily" title="Daily sales">
          {data.series.length === 0 ? (
            <EmptyState title="No paid orders in this period" />
          ) : (
            <table className="w-full text-left">
              <caption className="sr-only">Revenue and orders per day (India time)</caption>
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-2 pr-4 font-normal">
                    Day
                  </th>
                  <th scope="col" className="w-1/2 py-2 pr-4 font-normal">
                    Revenue
                  </th>
                  <th scope="col" className="py-2 text-right font-normal">
                    Orders
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.series.map((point) => (
                  <tr key={point.day}>
                    <th scope="row" className="py-2 pr-4 font-normal whitespace-nowrap">
                      {DAY.format(new Date(point.day))}
                    </th>
                    <td className="py-2 pr-4">
                      <div className="flex items-center gap-3">
                        <span
                          aria-hidden="true"
                          className="block h-2 bg-accent"
                          style={{ width: `${String((point.revenue_minor / best) * 60)}%` }}
                        />
                        <span className="tabular-nums">
                          {rupees(point.revenue_minor, data.currency)}
                        </span>
                      </div>
                    </td>
                    <td className="py-2 text-right tabular-nums">{point.orders}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>

        <div className="flex flex-col gap-10">
          <Section id="top" title="Best sellers">
            {data.top_products.length === 0 ? (
              <EmptyState title="Nothing sold yet in this period" />
            ) : (
              <ol className="flex flex-col divide-y divide-border border-y border-border">
                {data.top_products.map((product) => (
                  <li key={product.name} className="flex justify-between gap-4 py-3">
                    <span>{product.name}</span>
                    <span className="text-fg-muted tabular-nums">
                      {product.units} sold · {rupees(product.revenue_minor, data.currency)}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </Section>
          <Section id="low-stock" title="Low stock">
            {data.low_stock.length === 0 ? (
              <EmptyState title="Everything is above its low-stock level" />
            ) : (
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {data.low_stock.map((item) => (
                  <li key={item.id} className="flex justify-between gap-4 py-3">
                    <Link href={`/inventory/${item.id}`}>{item.name}</Link>
                    <Badge tone="sale">
                      {item.available} {item.unit} left
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
            {data.low_stock_total > data.low_stock.length ? (
              <Link href="/inventory?low=1">All {data.low_stock_total} low-stock items</Link>
            ) : null}
          </Section>
        </div>
      </div>
    </main>
  );
}
