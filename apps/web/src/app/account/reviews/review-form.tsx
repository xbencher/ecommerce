"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, Input, Textarea } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { saveReview } from "../manage-actions.ts";

const STARS = [5, 4, 3, 2, 1];

/** A new review (with `productId`) or an edit (with `reviewId`). */
export function ReviewForm({
  csrf,
  productId,
  reviewId,
  initial,
}: {
  readonly csrf: string;
  readonly productId?: string;
  readonly reviewId?: string;
  readonly initial?: { readonly rating: number; readonly title: string; readonly body: string };
}): ReactNode {
  const [state, action, pending] = useActionState(saveReview, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-5">
      <CsrfField token={csrf} />
      {productId === undefined ? null : <input type="hidden" name="product_id" value={productId} />}
      {reviewId === undefined ? null : <input type="hidden" name="review_id" value={reviewId} />}
      <FormAlert state={state} />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2">Your rating</legend>
        <div className="flex flex-wrap gap-4">
          {STARS.map((stars) => (
            <label key={stars} className="inline-flex min-h-11 items-center gap-2">
              <input
                type="radio"
                name="rating"
                value={stars}
                required
                defaultChecked={initial?.rating === stars}
                className="size-4"
              />
              <span>
                {stars} {stars === 1 ? "star" : "stars"}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <Input
        label="Title"
        name="title"
        required
        maxLength={120}
        defaultValue={initial?.title ?? ""}
      />
      <Textarea
        label="Your review"
        name="body"
        required
        minLength={10}
        maxLength={5000}
        rows={5}
        hint="Shown with your first name and initial once our team has read it."
        defaultValue={initial?.body ?? ""}
      />
      <Button type="submit" loading={pending}>
        {reviewId === undefined ? "Send review" : "Save changes"}
      </Button>
    </form>
  );
}
