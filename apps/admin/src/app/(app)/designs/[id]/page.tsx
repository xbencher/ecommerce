import { csrfToken } from "@repo/auth";
import { Badge, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { REVIEW_STATUS, when } from "@/lib/operations";

import { messageCustomer, redrawDesign, rejectDesign, sendProof } from "../../orders/actions.ts";

export const metadata: Metadata = { title: "Design" };

const RENDER_ERRORS: Record<string, string> = {
  image_too_large: "An image is too large to draw.",
  image_unreadable: "An image could not be read.",
  print_too_large: "The print file would be too large at 300 DPI.",
  artwork_missing: "A customer image is missing from storage.",
  not_customised: "This piece has no design to draw.",
};

export default async function DesignPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  const profile = await requirePermission("designs:read");
  const { id } = await params;
  const review = await must(
    (await adminApi()).GET("/admin/designs/{review_id}", {
      params: { path: { review_id: id } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  const reviewer = can(profile, "designs:review");
  const reviewable = review.status === "awaiting_review" || review.status === "changes_requested";
  const hidden = (
    <>
      <input type="hidden" name="review_id" value={review.id} />
      <input type="hidden" name="order_id" value={review.order_id} />
      <input type="hidden" name="expected_status" value={review.status} />
    </>
  );
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={
          <Link href="/designs" className="text-fg-muted">
            ← Design review
          </Link>
        }
        title={`${review.product_name} · order #${String(review.order_number)}`}
        description={`${review.variant_label} · quantity ${String(review.quantity)}`}
        actions={<Badge tone="accent">{REVIEW_STATUS[review.status]}</Badge>}
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-8">
          {review.proof_url === null ? (
            <p role="status" className="border-l-2 border-current pl-4">
              {review.render_error === null
                ? "The proof is being drawn. Reload in a few seconds."
                : (RENDER_ERRORS[review.render_error] ?? review.render_error)}
            </p>
          ) : (
            <Image
              src={review.proof_url}
              alt={`Proof of order ${String(review.order_number)}`}
              width={1600}
              height={1000}
              unoptimized
              className="h-auto w-full border border-border"
            />
          )}
          <Section id="choices" title="Choices">
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
              {review.choices.map((choice) => (
                <div key={`${choice.label}:${choice.value}`} className="contents">
                  <dt className="text-fg-muted">{choice.label}</dt>
                  <dd>{choice.value}</dd>
                </div>
              ))}
            </dl>
          </Section>
          <Section id="conversation" title="Conversation">
            <ol className="flex flex-col gap-4">
              {review.events.map((event) => (
                <li key={`${event.created_at}:${event.action}`} className="flex flex-col gap-1">
                  <span className="text-sm text-fg-muted">
                    {event.author ?? (event.party === "customer" ? "Customer" : "System")} ·{" "}
                    {event.action.replaceAll("_", " ")} · {when(event.created_at)}
                  </span>
                  {event.message === null ? null : (
                    <p className="whitespace-pre-line">{event.message}</p>
                  )}
                </li>
              ))}
            </ol>
          </Section>
        </div>
        <aside className="flex flex-col gap-8">
          <p>
            <Link href={`/orders/${review.order_id}`}>Open the order</Link>
          </p>
          {reviewer && reviewable && review.proof_url !== null ? (
            <ActionForm action={sendProof} csrf={csrf} submitLabel="Send proof to customer">
              {hidden}
              <Textarea label="Message (optional)" name="message" rows={3} maxLength={1000} />
            </ActionForm>
          ) : null}
          {reviewer && review.status !== "rejected" && review.status !== "approved" ? (
            <ActionForm
              action={messageCustomer}
              csrf={csrf}
              submitLabel="Send message"
              resetOnSuccess
            >
              {hidden}
              <Textarea
                label="Message to the customer"
                name="message"
                rows={3}
                maxLength={1000}
                required
              />
            </ActionForm>
          ) : null}
          {reviewer && review.status !== "rejected" && review.render_error !== null ? (
            <ActionForm
              action={redrawDesign}
              csrf={csrf}
              submitLabel="Draw again"
              variant="secondary"
            >
              {hidden}
            </ActionForm>
          ) : null}
          {reviewer && reviewable ? (
            <ActionForm
              action={rejectDesign}
              csrf={csrf}
              submitLabel="Reject design"
              variant="secondary"
              confirm="Reject this design? The customer is told why; the order can then be cancelled and refunded."
            >
              {hidden}
              <Textarea
                label="Why it cannot be made"
                name="message"
                rows={3}
                maxLength={1000}
                required
              />
            </ActionForm>
          ) : null}
          {review.files_purged ? (
            <p className="text-fg-muted">
              Files for this closed order were removed under the retention policy.
            </p>
          ) : null}
          {review.status === "approved" && can(profile, "orders:export") ? (
            review.print_file_ready ? (
              <a href={`/designs/${review.id}/print-file`}>Download print-ready files (ZIP)</a>
            ) : review.files_purged ? null : (
              <p className="text-fg-muted">The print-ready files are being prepared.</p>
            )
          ) : null}
        </aside>
      </div>
    </main>
  );
}
