import { Badge } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { Thumbnail } from "@/components/thumbnail";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { first, REVIEW_STATUS, when, type ReviewStatus } from "@/lib/operations";

export const metadata: Metadata = { title: "Design review" };

const TABS: readonly ReviewStatus[] = [
  "awaiting_review",
  "changes_requested",
  "proof_sent",
  "approved",
  "rejected",
];
const filtersSchema = z.object({
  status: z.enum(TABS).optional().catch(undefined),
  page: z.coerce.number().int().min(1).max(10_000).catch(1),
});
const PAGE_SIZE = 25;

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/** The atelier's queue: designs waiting for a proof (oldest first), then the rest. */
export default async function DesignsPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("designs:read");
  const raw = await searchParams;
  const filters = filtersSchema.parse({ status: first(raw["status"]), page: first(raw["page"]) });
  const queue = await must(
    (await adminApi()).GET("/admin/designs", {
      params: {
        query: { status: filters.status ?? null, page: filters.page, page_size: PAGE_SIZE },
      },
    }),
  );
  const pages = Math.max(1, Math.ceil(queue.total / PAGE_SIZE));
  function link(status: ReviewStatus | undefined, page = 1): Route {
    const query = new URLSearchParams();
    if (status !== undefined) query.set("status", status);
    if (page > 1) query.set("page", String(page));
    const qs = query.toString();
    return qs === "" ? "/designs" : `/designs?${qs}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader title="Design review" description={`${String(queue.total)} designs`} />
      <nav aria-label="Design status">
        <ul className="flex flex-wrap gap-x-5 gap-y-2">
          <li>
            <Link
              href={link(undefined)}
              aria-current={filters.status === undefined ? "page" : undefined}
              className="aria-[current=page]:underline aria-[current=page]:underline-offset-4"
            >
              Needs the atelier
            </Link>
          </li>
          {TABS.map((status) => (
            <li key={status}>
              <Link
                href={link(status)}
                aria-current={filters.status === status ? "page" : undefined}
                className="aria-[current=page]:underline aria-[current=page]:underline-offset-4"
              >
                {REVIEW_STATUS[status]}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <Section id="queue" title="Designs">
        {queue.items.length === 0 ? (
          <EmptyState title="All clear">
            <p className="text-fg-muted">Customised pieces appear here once their order is paid.</p>
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {queue.items.map((review) => (
              <li key={review.id} className="flex items-center gap-4 py-4">
                <Thumbnail src={review.proof_url} alt="" size={64} />
                <div className="flex grow flex-col">
                  <Link href={`/designs/${review.id}`}>
                    #{review.order_number} · {review.product_name}
                  </Link>
                  <span className="text-sm text-fg-muted">
                    {review.variant_label} · ×{review.quantity} · waiting since{" "}
                    {when(review.updated_at)}
                  </span>
                </div>
                <Badge tone={review.render_error === null ? "neutral" : "sale"}>
                  {review.render_error === null ? REVIEW_STATUS[review.status] : "Could not draw"}
                </Badge>
              </li>
            ))}
          </ul>
        )}
        {pages > 1 ? (
          <nav aria-label="Pages" className="flex items-center justify-between gap-4">
            {filters.page > 1 ? (
              <Link href={link(filters.status, filters.page - 1)} rel="prev">
                ← Previous
              </Link>
            ) : (
              <span />
            )}
            <span className="text-fg-muted">
              Page {filters.page} of {pages}
            </span>
            {filters.page < pages ? (
              <Link href={link(filters.status, filters.page + 1)} rel="next">
                Next →
              </Link>
            ) : (
              <span />
            )}
          </nav>
        ) : null}
      </Section>
    </main>
  );
}
