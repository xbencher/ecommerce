import { csrfToken } from "@repo/auth";
import { Badge, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { REFUND_STATUS, rupees, when } from "@/lib/operations";

import { approveRefund, rejectRefund } from "../orders/actions.ts";

export const metadata: Metadata = { title: "Refunds" };

/** Refund requests awaiting a decision. Nobody can approve a refund they asked for. */
export default async function RefundsPage(): Promise<ReactNode> {
  await requirePermission("orders:read");
  const queue = await must(
    (await adminApi()).GET("/admin/refunds", {
      params: { query: { status: "requested", page: 1, page_size: 100 } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Refunds"
        description="Requests waiting for approval. Approving sends the refund to the payment provider."
      />
      <Section id="waiting" title={`Waiting (${String(queue.total)})`}>
        {queue.items.length === 0 ? (
          <EmptyState title="Nothing waiting">
            <p className="text-fg-muted">Refund requests from order pages appear here.</p>
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {queue.items.map((refund) => (
              <li key={refund.id} className="flex flex-col gap-3 py-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <Link href={`/orders/${refund.order_id}`}>
                    Order #{refund.order_number} · {rupees(refund.amount_minor, refund.currency)}
                  </Link>
                  <Badge tone="neutral">{REFUND_STATUS[refund.status]}</Badge>
                </div>
                <p className="text-sm text-fg-muted">
                  {refund.reason} — asked by {refund.requested_by}, {when(refund.created_at)}
                </p>
                {refund.can_decide ? (
                  <div className="grid gap-6 md:grid-cols-2">
                    <ActionForm action={approveRefund} csrf={csrf} submitLabel="Approve and send">
                      <input type="hidden" name="order_id" value={refund.order_id} />
                      <input type="hidden" name="refund_id" value={refund.id} />
                      <Input label="Note (optional)" name="note" maxLength={500} />
                    </ActionForm>
                    <ActionForm
                      action={rejectRefund}
                      csrf={csrf}
                      submitLabel="Reject"
                      variant="secondary"
                    >
                      <input type="hidden" name="order_id" value={refund.order_id} />
                      <input type="hidden" name="refund_id" value={refund.id} />
                      <Input label="Reason" name="note" minLength={5} maxLength={500} required />
                    </ActionForm>
                  </div>
                ) : (
                  <p className="text-sm text-fg-muted">
                    You asked for this refund, or cannot approve refunds: someone else decides.
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </main>
  );
}
