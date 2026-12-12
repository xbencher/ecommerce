"use server";

import { reach, verifyCsrfValue } from "@repo/auth";
import { revalidatePath } from "next/cache";
import { z } from "zod";

import { refused, settle, STALE, type ActionResult } from "@/lib/action-result";
import { authConfig } from "@/lib/auth";
import { orderPath, orderViewerApi } from "@/lib/orders";

/**
 * The customer's answer to a proof. `revision` is the proof they were looking at: if the
 * atelier has sent a newer one since, the API refuses and the page shows the latest.
 */

const decision = z.object({
  orderId: z.uuid(),
  reviewId: z.uuid(),
  revision: z.int().min(1).max(1000),
});
const message = z.string().trim().min(1).max(1000);

export async function approveProof(csrf: string, input: unknown): Promise<ActionResult<null>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = decision.safeParse(input);
  if (!parsed.success) return refused(STALE);
  const { orderId, reviewId, revision } = parsed.data;
  const api = await orderViewerApi(orderId);
  if (api === null) return refused(STALE);
  const settled = settle(
    await reach(
      api.POST("/orders/{order_id}/designs/{review_id}/approve", {
        params: { path: { order_id: orderId, review_id: reviewId } },
        body: { revision },
      }),
    ),
  );
  revalidatePath(orderPath(orderId));
  return settled.ok ? { ok: true, data: null } : settled;
}

export async function requestChanges(
  csrf: string,
  input: unknown,
  note: string,
): Promise<ActionResult<null>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = decision.safeParse(input);
  const text = message.safeParse(note);
  if (!parsed.success) return refused(STALE);
  if (!text.success) return refused("Tell the atelier what you would like changed.");
  const { orderId, reviewId, revision } = parsed.data;
  const api = await orderViewerApi(orderId);
  if (api === null) return refused(STALE);
  const settled = settle(
    await reach(
      api.POST("/orders/{order_id}/designs/{review_id}/changes", {
        params: { path: { order_id: orderId, review_id: reviewId } },
        body: { revision, message: text.data },
      }),
    ),
  );
  revalidatePath(orderPath(orderId));
  return settled.ok ? { ok: true, data: null } : settled;
}
