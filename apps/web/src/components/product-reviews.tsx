import Link from "next/link";
import type { ReactNode } from "react";

import { getProductReviews } from "@/lib/catalog";
import { longDate } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

function Stars({ rating }: { readonly rating: number }): ReactNode {
  return (
    <>
      <span className="sr-only">Rated {rating} out of 5</span>
      <span aria-hidden="true" className="tracking-widest">
        {"★".repeat(rating)}
        {"☆".repeat(5 - rating)}
      </span>
    </>
  );
}

/** Published reviews: the rating summary and the most recent reviews. */
export async function ProductReviews({
  productId,
}: {
  readonly productId: string;
}): Promise<ReactNode> {
  const reviews = await getProductReviews(productId, 1);
  if (reviews === null) return null;
  const { summary } = reviews;
  return (
    <section
      id="reviews"
      aria-labelledby="reviews-heading"
      className="flex flex-col gap-8 scroll-mt-8"
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h2 id="reviews-heading" className="text-3xl">
          Reviews
        </h2>
        <Link href={storefrontHref("/account/reviews")} className="text-sm">
          Review a piece you received
        </Link>
      </div>
      {summary === null ? (
        <p className="text-fg-muted">No reviews yet.</p>
      ) : (
        <div className="grid gap-10 md:grid-cols-[16rem_1fr]">
          <div className="flex flex-col gap-3">
            <p className="font-display text-5xl">{summary.average.toFixed(1)}</p>
            <p className="text-sm text-fg-muted">
              <Stars rating={Math.round(summary.average)} /> · {summary.count}{" "}
              {summary.count === 1 ? "review" : "reviews"}
            </p>
            <dl className="flex flex-col gap-1 text-sm">
              {[5, 4, 3, 2, 1].map((stars) => {
                const count = summary.stars[stars - 1] ?? 0;
                const share = summary.count === 0 ? 0 : Math.round((count / summary.count) * 100);
                return (
                  <div key={stars} className="grid grid-cols-[3rem_1fr_2.5rem] items-center gap-2">
                    <dt>{stars} star</dt>
                    <dd className="h-1.5 bg-surface-raised" aria-hidden="true">
                      <div className="h-full bg-fg" style={{ width: `${String(share)}%` }} />
                    </dd>
                    <dd className="text-right text-fg-muted">{count}</dd>
                  </div>
                );
              })}
            </dl>
          </div>
          <div className="flex flex-col gap-6">
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {reviews.reviews.map((review) => (
                <li key={review.id}>
                  <article className="flex flex-col gap-2 py-6">
                    <p>
                      <Stars rating={review.rating} />
                    </p>
                    <h3 className="text-lg">{review.title}</h3>
                    <p className="whitespace-pre-line text-fg-muted">{review.body}</p>
                    <p className="text-sm text-fg-muted">
                      {review.author}
                      {review.verified_purchase ? " · Verified purchase" : ""} ·{" "}
                      <time dateTime={review.created_at}>{longDate(review.created_at)}</time>
                    </p>
                  </article>
                </li>
              ))}
            </ul>
            {reviews.pages > 1 ? (
              <p className="text-sm text-fg-muted">
                Showing the {reviews.reviews.length} most recent of {summary.count} reviews.
              </p>
            ) : null}
          </div>
        </div>
      )}
    </section>
  );
}
