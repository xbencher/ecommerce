import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { customerApi, load, type MyReview } from "@/lib/account";
import { authConfig } from "@/lib/auth";
import { day } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

import { AccountShell, ActionButton } from "../account-shell.tsx";
import { deleteReview } from "../manage-actions.ts";
import { ReviewForm } from "./review-form.tsx";

export const metadata: Metadata = { title: "Your reviews", robots: { index: false } };

const STATUS: Readonly<Record<MyReview["status"], string>> = {
  pending: "Waiting to be read",
  approved: "Published",
  rejected: "Not published",
};

type SearchParams = Record<string, string | string[] | undefined>;

export default async function ReviewsPage({
  searchParams,
}: {
  readonly searchParams: Promise<SearchParams>;
}): Promise<ReactNode> {
  const query = await searchParams;
  const api = await customerApi("/account/reviews");
  const overview = await load("/account/reviews", api.GET("/account/reviews"));
  const csrf = await csrfToken(authConfig);
  const editing = typeof query["edit"] === "string" ? query["edit"] : null;
  const writing = typeof query["product"] === "string" ? query["product"] : null;
  return (
    <AccountShell
      title="Your reviews"
      description="You can review pieces once they have been delivered. Reviews are read by our team before they appear."
    >
      {query["saved"] === "1" ? (
        <p role="status" className="border border-border p-4">
          Thank you. Your review will appear once our team has read it.
        </p>
      ) : null}
      <section aria-labelledby="to-review" className="flex flex-col gap-4">
        <h2 id="to-review" className="text-2xl">
          Waiting for your review
        </h2>
        {overview.to_review.length === 0 ? (
          <p className="text-fg-muted">Nothing to review just now.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {overview.to_review.map((product) => (
              <li key={product.id} className="flex flex-col gap-4 py-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <Link href={storefrontHref(product.path)}>{product.name}</Link>
                  {writing === product.id ? null : (
                    <Link
                      href={storefrontHref(`/account/reviews?product=${product.id}#write`)}
                      className="text-sm"
                    >
                      Write a review
                    </Link>
                  )}
                </div>
                {writing === product.id ? (
                  <div id="write">
                    <ReviewForm csrf={csrf} productId={product.id} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="written" className="flex flex-col gap-4">
        <h2 id="written" className="text-2xl">
          Your reviews
        </h2>
        {overview.reviews.length === 0 ? (
          <p className="text-fg-muted">You have not written a review yet.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {overview.reviews.map((review) => (
              <li key={review.id} className="flex flex-col gap-3 py-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  {review.product_path === null ? (
                    <span>{review.product_name}</span>
                  ) : (
                    <Link href={storefrontHref(review.product_path)}>{review.product_name}</Link>
                  )}
                  <span className="label-caps text-fg-muted">{STATUS[review.status]}</span>
                </div>
                {editing === review.id ? (
                  <ReviewForm
                    csrf={csrf}
                    reviewId={review.id}
                    initial={{ rating: review.rating, title: review.title, body: review.body }}
                  />
                ) : (
                  <>
                    <p>
                      <span className="sr-only">Rated {review.rating} out of 5: </span>
                      <span aria-hidden="true">
                        {"★".repeat(review.rating)}
                        {"☆".repeat(5 - review.rating)}
                      </span>{" "}
                      <strong className="font-normal">{review.title}</strong>
                    </p>
                    <p className="whitespace-pre-line text-fg-muted">{review.body}</p>
                    <p className="text-sm text-fg-muted">Written {day(review.created_at)}</p>
                    <div className="flex flex-wrap gap-x-5">
                      <Link
                        href={storefrontHref(`/account/reviews?edit=${review.id}`)}
                        className="inline-flex min-h-11 items-center text-sm"
                      >
                        Edit
                      </Link>
                      <ActionButton
                        action={deleteReview}
                        csrf={csrf}
                        fields={{ review_id: review.id }}
                        label="Delete"
                        variant="danger"
                      />
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </AccountShell>
  );
}
