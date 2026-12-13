import { csrfToken } from "@repo/auth";
import { Badge, Button, Checkbox, Input, Select, Textarea } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first, rupees, when } from "@/lib/operations";

import { issueGiftCard } from "./actions.ts";
import { cardState, STATUS_LABEL, STATUSES } from "./describe.ts";

export const metadata: Metadata = { title: "Gift cards" };

const filtersSchema = z.object({
  q: z.string().trim().min(1).max(120).optional().catch(undefined),
  status: z.enum(STATUSES).optional().catch(undefined),
  cursor: z.string().max(200).optional().catch(undefined),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function GiftCardsPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("gift_cards:manage");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    q: first(raw["q"]),
    status: first(raw["status"]),
    cursor: first(raw["cursor"]),
  });
  const result = await must(
    (await adminApi()).GET("/admin/gift-cards", {
      params: {
        query: {
          q: filters.q ?? null,
          status: filters.status ?? null,
          cursor: filters.cursor ?? null,
        },
      },
    }),
  );
  function nextLink(cursor: string): Route {
    const query = new URLSearchParams();
    if (filters.q !== undefined) query.set("q", filters.q);
    if (filters.status !== undefined) query.set("status", filters.status);
    query.set("cursor", cursor);
    return `/marketing/gift-cards?${query.toString()}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Gift cards"
        description="Store credit, spent at checkout as a payment: GST is charged on the pieces bought, not on the card. A code is shown once, when the card is issued."
      />
      <search>
        <form
          method="get"
          action="/marketing/gift-cards"
          className="grid items-end gap-4 md:grid-cols-[2fr_1fr_auto]"
        >
          <Input
            label="Last four characters or recipient email"
            name="q"
            type="search"
            maxLength={120}
            defaultValue={filters.q ?? ""}
          />
          <Select
            label="Status"
            name="status"
            placeholder="Any"
            options={STATUSES.map((status) => ({ value: status, label: STATUS_LABEL[status] }))}
            defaultValue={filters.status ?? ""}
          />
          <Button type="submit" variant="secondary">
            Filter
          </Button>
        </form>
      </search>
      <Section id="cards" title="Cards">
        {result.cards.length === 0 ? (
          <EmptyState title={filters.q === undefined ? "No gift cards yet" : "Nothing matches"}>
            {filters.q === undefined && filters.status === undefined ? null : (
              <Link href="/marketing/gift-cards">Clear the filters</Link>
            )}
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {result.cards.map((card) => {
              const state = cardState(card);
              return (
                <li
                  key={card.id}
                  className="flex flex-wrap items-center justify-between gap-4 py-3"
                >
                  <span className="flex flex-col">
                    <Link href={`/marketing/gift-cards/${card.id}`} className="font-mono">
                      …{card.code_last4}
                    </Link>
                    <span className="text-sm text-fg-muted">
                      {rupees(card.balance_minor, card.currency)} of{" "}
                      {rupees(card.initial_minor, card.currency)} left
                      {card.recipient_email === null ? "" : ` · ${card.recipient_email}`} · valid
                      until {when(card.expires_at)}
                    </span>
                  </span>
                  {state === null ? null : <Badge>{state}</Badge>}
                </li>
              );
            })}
          </ul>
        )}
        {result.next_cursor === null ? null : (
          <Link href={nextLink(result.next_cursor)} rel="next" className="self-end">
            Older cards →
          </Link>
        )}
      </Section>
      <Section
        id="issue"
        title="Issue a gift card"
        description="Valid for a year unless you choose a date (at most three years ahead)."
      >
        <ActionForm
          action={issueGiftCard}
          csrf={await csrfToken(authConfig)}
          submitLabel="Issue gift card"
          resetOnSuccess
        >
          <div className="grid gap-5 md:grid-cols-2">
            <Input label="Amount (₹)" name="amount" inputMode="decimal" required />
            <Input label="Valid until (optional)" name="expires_on" type="date" />
            <Input label="Recipient's name (optional)" name="recipient_name" maxLength={120} />
            <Input
              label="Recipient's email (optional)"
              name="recipient_email"
              type="email"
              maxLength={254}
            />
          </div>
          <Textarea
            label="Message for the recipient (optional)"
            name="message"
            maxLength={300}
            rows={3}
          />
          <Input
            label="Why it was issued (staff only)"
            name="note"
            maxLength={300}
            placeholder="Goodwill for order #1042, sold in store…"
          />
          <Checkbox label="Email the card to the recipient" name="send_email" />
        </ActionForm>
      </Section>
    </main>
  );
}
