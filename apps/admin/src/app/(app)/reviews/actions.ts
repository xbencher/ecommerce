"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { mutate, text } from "@/lib/mutation";

/** Publish or turn down a customer review. The version check refuses a review edited since. */
export async function decideReview(
  id: string,
  decision: "approved" | "rejected",
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ expected_updated_at: z.iso.datetime({ offset: true }) }),
    read: (f) => ({ expected_updated_at: text(f, "expected_updated_at") }),
    invalid: "Reload the page and try again.",
    call: (api, body) =>
      api.PUT("/admin/reviews/{review_id}/status", {
        params: { path: { review_id: z.uuid().parse(id) } },
        body: { status: decision, expected_updated_at: body.expected_updated_at },
      }),
    revalidate: ["/reviews"],
    notice: decision === "approved" ? "Published." : "Turned down.",
  });
}
