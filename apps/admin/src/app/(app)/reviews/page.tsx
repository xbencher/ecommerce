import { csrfToken } from "@repo/auth";
import type { components } from "@repo/api-client";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first, when } from "@/lib/operations";

import { decideReview } from "./actions.ts";

export const metadata: Metadata = { title: "Reviews" };

type Status = components["schemas"]["ReviewStatus"];

const TABS: readonly { status: Status; label: string }[] = [
  { status: "pending", label: "Waiting" },
  { status: "approved", label: "Published" },
  { status: "rejected", label: "Turned down" },
];

function statusFrom(raw: string | undefined): Status {
  return TABS.find((tab) => tab.status === raw)?.status ?? "pending";
}

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function ReviewsPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("reviews:moderate");
  const raw = await searchParams;
  const status = statusFrom(first(raw["status"]));
  const cursor = first(raw["cursor"]) ?? null;
  const page = await must(
    (await adminApi()).GET("/admin/reviews", { params: { query: { status, cursor } } }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Reviews"
        description="Customer reviews appear on product pages only once published. An edited review comes back here."
      />
      <nav aria-label="Review status">
        <ul className="flex flex-wrap gap-6">
          {TABS.map((tab) => (
            <li key={tab.status}>
              <Link
                href={`/reviews?status=${tab.status}`}
                aria-current={tab.status === status ? "page" : undefined}
                className={tab.status === status ? "font-medium" : "text-fg-muted"}
              >
                {tab.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <Section id="list" title={TABS.find((tab) => tab.status === status)?.label ?? "Reviews"}>
        {page.reviews.length === 0 ? (
          <EmptyState title="Nothing here" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {page.reviews.map((review) => (
              <li key={review.id} className="flex flex-col gap-3 py-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-medium">{review.product_name}</span>
                  <span className="text-sm text-fg-muted">
                    {review.rating} of 5 · {review.author_name} ({review.author_email})
                    {review.verified_purchase ? " · verified purchase" : ""} ·{" "}
                    {when(review.updated_at)}
                  </span>
                </div>
                <p className="font-medium">{review.title}</p>
                <p className="whitespace-pre-line text-fg-muted">{review.body}</p>
                <div className="flex flex-wrap gap-3">
                  {review.status === "approved" ? null : (
                    <ActionForm
                      action={decideReview.bind(null, review.id, "approved")}
                      csrf={csrf}
                      submitLabel="Publish"
                    >
                      <input type="hidden" name="expected_updated_at" value={review.updated_at} />
                    </ActionForm>
                  )}
                  {review.status === "rejected" ? null : (
                    <ActionForm
                      action={decideReview.bind(null, review.id, "rejected")}
                      csrf={csrf}
                      submitLabel={review.status === "approved" ? "Unpublish" : "Turn down"}
                      variant="secondary"
                    >
                      <input type="hidden" name="expected_updated_at" value={review.updated_at} />
                    </ActionForm>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        {page.next_cursor === null ? null : (
          <Link
            href={`/reviews?status=${status}&cursor=${page.next_cursor}`}
            rel="next"
            className="self-end"
          >
            Older reviews →
          </Link>
        )}
      </Section>
    </main>
  );
}
