"use client";

import type { components } from "@repo/api-client";
import { Button, Textarea } from "@repo/ui";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState, useTransition, type ReactNode } from "react";

import { approveProof, requestChanges } from "./actions.ts";

type Review = components["schemas"]["ReviewOut"];

const STATUS: Record<Review["status"], string> = {
  awaiting_review: "Our atelier is preparing your proof.",
  proof_sent: "Your proof is ready. Please check it carefully.",
  changes_requested: "Thank you — the atelier is working on your changes.",
  approved: "Approved. Your piece is being made exactly as shown.",
  rejected: "We could not make this design. Our message below explains why.",
};

const WHEN = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});

/**
 * One customised piece in review: the atelier's proof, the conversation about it, and (while
 * a proof awaits the customer) approve or ask for changes.
 */
export function ProofReview({
  orderId,
  review,
  csrf,
}: {
  readonly orderId: string;
  readonly review: Review;
  readonly csrf: string;
}): ReactNode {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [problem, setProblem] = useState<string | null>(null);
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState("");
  const decision = { orderId, reviewId: review.id, revision: review.proof_revision };
  const deciding = review.status === "proof_sent";
  const messages = review.events.filter((event) => event.message !== null);

  function decide(action: () => Promise<{ ok: boolean; message?: string }>): void {
    setProblem(null);
    start(async () => {
      const result = await action();
      if (!result.ok) setProblem(result.message ?? "Please try again.");
      else setChanging(false);
      router.refresh();
    });
  }

  return (
    <article className="flex flex-col gap-4 border border-border p-5">
      <header className="flex flex-col gap-1">
        <h3 className="text-xl">{review.product_name}</h3>
        <p className="text-sm text-fg-muted">
          {[review.variant_label, `Quantity ${String(review.quantity)}`].join(" · ")}
        </p>
      </header>
      <p role="status">{STATUS[review.status]}</p>
      {review.proof_url === null ? null : (
        <figure className="flex flex-col gap-2">
          <Image
            src={review.proof_url}
            alt={`Proof ${String(review.proof_revision)} of your ${review.product_name}`}
            width={1600}
            height={1000}
            unoptimized
            className="h-auto w-full border border-border bg-surface"
          />
          <figcaption className="text-sm text-fg-muted">
            Proof {review.proof_revision}. Colours on screen are a close guide; thread and fabric
            are matched by hand.
          </figcaption>
        </figure>
      )}
      {review.choices.length === 0 ? null : (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          {review.choices.map((choice) => (
            <div key={`${choice.label}:${choice.value}`} className="contents">
              <dt className="text-fg-muted">{choice.label}</dt>
              <dd>{choice.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {messages.length === 0 ? null : (
        <ol className="flex flex-col gap-3 border-l-2 border-border pl-4" aria-label="Messages">
          {messages.map((event) => (
            <li key={`${event.created_at}:${event.action}`} className="flex flex-col gap-1">
              <span className="text-sm text-fg-muted">
                {event.party === "customer" ? "You" : (event.author ?? "The atelier")} ·{" "}
                {WHEN.format(new Date(event.created_at))}
              </span>
              <p className="whitespace-pre-line">{event.message}</p>
            </li>
          ))}
        </ol>
      )}
      {!deciding ? null : (
        <div className="flex flex-col gap-4">
          {changing ? (
            <>
              <Textarea
                label="What would you like changed?"
                name="note"
                rows={4}
                maxLength={1000}
                value={note}
                onChange={(event) => {
                  setNote(event.target.value);
                }}
              />
              <div className="flex flex-wrap gap-3">
                <Button
                  loading={pending}
                  onClick={() => {
                    decide(() => requestChanges(csrf, decision, note));
                  }}
                >
                  Send to the atelier
                </Button>
                <Button
                  variant="ghost"
                  disabled={pending}
                  onClick={() => {
                    setChanging(false);
                  }}
                >
                  Cancel
                </Button>
              </div>
            </>
          ) : (
            <div className="flex flex-wrap gap-3">
              <Button
                loading={pending}
                onClick={() => {
                  decide(() => approveProof(csrf, decision));
                }}
              >
                Approve this proof
              </Button>
              <Button
                variant="secondary"
                disabled={pending}
                onClick={() => {
                  setChanging(true);
                }}
              >
                Ask for changes
              </Button>
            </div>
          )}
          <p className="text-sm text-fg-muted">
            Once you approve, we start making your piece exactly as shown.
          </p>
        </div>
      )}
      {problem === null ? null : (
        <p role="alert" className="text-error">
          {problem}
        </p>
      )}
    </article>
  );
}
