import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { rupees, when } from "@/lib/operations";

import { disableGiftCard, enableGiftCard } from "../actions.ts";
import { cardState, ENTRY_LABEL } from "../describe.ts";

export const metadata: Metadata = { title: "Gift card" };

export default async function GiftCardPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  await requirePermission("gift_cards:manage");
  const { id } = await params;
  const { card, entries } = await must(
    (await adminApi()).GET("/admin/gift-cards/{card_id}", {
      params: { path: { card_id: id } },
    }),
  );
  const state = cardState(card);
  const csrf = await csrfToken(authConfig);
  const facts: [string, string][] = [
    ["Balance", rupees(card.balance_minor, card.currency)],
    ["Issued for", rupees(card.initial_minor, card.currency)],
    ["Valid until", when(card.expires_at)],
    ["Issued", when(card.created_at)],
    ["Recipient", [card.recipient_name, card.recipient_email].filter(Boolean).join(" · ") || "—"],
    ["Note", card.note === "" ? "—" : card.note],
  ];
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/gift-cards">← Gift cards</Link>}
        title={`Gift card …${card.code_last4}`}
        description="The code itself is not stored; the recipient has it."
        actions={state === null ? <Badge tone="accent">Active</Badge> : <Badge>{state}</Badge>}
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Section
          id="ledger"
          title="Ledger"
          description="Every change to the balance, newest first."
        >
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {entries.map((entry) => (
              <li
                key={entry.id}
                className="flex flex-wrap items-baseline justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <span>{ENTRY_LABEL[entry.kind]}</span>
                  <span className="text-sm text-fg-muted">
                    {when(entry.created_at)}
                    {entry.order_id === null || entry.order_number === null ? null : (
                      <>
                        {" · "}
                        <Link href={`/orders/${entry.order_id}`}>
                          Order #{String(entry.order_number)}
                        </Link>
                      </>
                    )}
                    {entry.note === "" ? "" : ` · ${entry.note}`}
                  </span>
                </span>
                <span className="text-right tabular-nums">
                  {entry.amount_minor > 0 ? "+" : "−"}
                  {rupees(Math.abs(entry.amount_minor), card.currency)}
                  <span className="block text-sm text-fg-muted">
                    leaves {rupees(entry.balance_after_minor, card.currency)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </Section>
        <aside className="flex flex-col gap-10">
          <Section id="card" title="Card">
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
              {facts.map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-fg-muted">{label}</dt>
                  <dd className="break-words">{value}</dd>
                </div>
              ))}
            </dl>
            {card.status === "active" ? (
              <ActionForm
                action={disableGiftCard}
                csrf={csrf}
                submitLabel="Cancel this card"
                variant="secondary"
                confirm="Cancel this gift card? It can no longer be used until it is re-enabled."
              >
                <input type="hidden" name="card_id" value={card.id} />
              </ActionForm>
            ) : (
              <ActionForm action={enableGiftCard} csrf={csrf} submitLabel="Re-enable this card">
                <input type="hidden" name="card_id" value={card.id} />
              </ActionForm>
            )}
          </Section>
        </aside>
      </div>
    </main>
  );
}
