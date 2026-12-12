import { Badge, Button, Input, Select } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { first, when } from "@/lib/operations";

export const metadata: Metadata = { title: "Newsletter" };

type Status = Schemas["SubscriberStatus"];

const STATUS: Record<Status, string> = {
  pending: "Awaiting confirmation",
  subscribed: "Subscribed",
  unsubscribed: "Unsubscribed",
};
const STATUS_KEYS: readonly Status[] = ["subscribed", "pending", "unsubscribed"];

const filtersSchema = z.object({
  status: z.enum(STATUS_KEYS).optional().catch(undefined),
  q: z.string().trim().min(1).max(120).optional().catch(undefined),
  cursor: z.string().max(200).optional().catch(undefined),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function NewsletterPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("newsletter:manage");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    status: first(raw["status"]),
    q: first(raw["q"]),
    cursor: first(raw["cursor"]),
  });
  const page = await must(
    (await adminApi()).GET("/admin/marketing/newsletter", {
      params: {
        query: {
          status: filters.status ?? null,
          q: filters.q ?? null,
          cursor: filters.cursor ?? null,
        },
      },
    }),
  );
  const query = new URLSearchParams();
  if (filters.status !== undefined) query.set("status", filters.status);
  if (filters.q !== undefined) query.set("q", filters.q);
  const exportLink = `/marketing/newsletter/export?${query.toString()}`;
  function nextLink(cursor: string): Route {
    const next = new URLSearchParams(query);
    next.set("cursor", cursor);
    return `/marketing/newsletter?${next.toString()}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Newsletter"
        description="Only addresses that confirmed by email count as subscribed (double opt-in). Sending campaigns comes later."
        actions={
          <a href={exportLink} download>
            Export CSV
          </a>
        }
      />
      <dl className="grid gap-4 sm:grid-cols-3">
        {STATUS_KEYS.map((status) => (
          <div key={status} className="border border-border px-5 py-4">
            <dt className="label-caps text-fg-muted">{STATUS[status]}</dt>
            <dd className="text-3xl tabular-nums">{page.counts[status] ?? 0}</dd>
          </div>
        ))}
      </dl>
      <search>
        <form method="get" className="grid items-end gap-4 md:grid-cols-[2fr_1fr_auto]">
          <Input
            label="Email"
            name="q"
            type="search"
            maxLength={120}
            defaultValue={filters.q ?? ""}
          />
          <Select
            label="Status"
            name="status"
            placeholder="All"
            options={STATUS_KEYS.map((key) => ({ value: key, label: STATUS[key] }))}
            defaultValue={filters.status ?? ""}
          />
          <Button type="submit" variant="secondary">
            Filter
          </Button>
        </form>
      </search>
      <Section id="subscribers" title="Addresses">
        {page.subscribers.length === 0 ? (
          <EmptyState title="Nobody matches" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {page.subscribers.map((subscriber) => (
              <li
                key={subscriber.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <span className="break-all">{subscriber.email}</span>
                  <span className="text-sm text-fg-muted">
                    Signed up {when(subscriber.created_at)} from {subscriber.source}
                  </span>
                </span>
                <Badge tone={subscriber.status === "subscribed" ? "accent" : "neutral"}>
                  {STATUS[subscriber.status]}
                </Badge>
              </li>
            ))}
          </ul>
        )}
        {page.next_cursor === null ? null : (
          <Link href={nextLink(page.next_cursor)} rel="next" className="self-end">
            Older sign-ups →
          </Link>
        )}
      </Section>
    </main>
  );
}
