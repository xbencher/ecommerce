"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { checked, money, mutate, optional, text } from "@/lib/mutation";

/** Gift cards as the signed-in admin: issue one (its code is shown once), cancel, re-enable. */

const uuid = z.uuid();
const CARDS = "/marketing/gift-cards";
const MAX_VALUE = 10_000_000;

const issueSchema = z
  .object({
    amount_minor: z.int().min(100).max(MAX_VALUE),
    expires_on: z.iso.date().nullable(),
    recipient_name: z.string().trim().min(1).max(120).nullable(),
    recipient_email: z.email().max(254).nullable(),
    message: z.string().trim().min(1).max(300).nullable(),
    note: z.string().trim().max(300),
    send_email: z.boolean(),
  })
  .refine((card) => !card.send_email || card.recipient_email !== null);

export async function issueGiftCard(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: issueSchema,
    read: (f) => ({
      amount_minor: money(f, "amount"),
      expires_on: optional(f, "expires_on"),
      recipient_name: optional(f, "recipient_name"),
      recipient_email: optional(f, "recipient_email"),
      message: optional(f, "message"),
      note: text(f, "note"),
      send_email: checked(f, "send_email"),
    }),
    invalid:
      "Enter an amount between ₹1 and ₹1,00,000. To email the card, add the recipient's address.",
    call: (api, input) => api.POST("/admin/gift-cards", { body: input }),
    revalidate: [CARDS],
    // The only time the code exists outside the recipient's email: it is not stored.
    notice: (issued) =>
      `Gift card issued. Its code is ${issued.code}. Copy it now: it will not be shown again.${issued.emailed ? " It has also been emailed to the recipient." : ""}`,
  });
}

function toggle(disabled: boolean, notice: string) {
  return async (previous: FormState, form: FormData): Promise<FormState> => {
    const id = text(form, "card_id");
    return mutate(previous, form, {
      schema: z.object({ id: uuid }),
      read: () => ({ id }),
      invalid: "This gift card could not be read. Reload the page.",
      call: (api, input) =>
        api.POST(
          disabled ? "/admin/gift-cards/{card_id}/disable" : "/admin/gift-cards/{card_id}/enable",
          { params: { path: { card_id: input.id } } },
        ),
      revalidate: [CARDS, `${CARDS}/${id}`],
      notice,
    });
  };
}

export const disableGiftCard = toggle(true, "Cancelled. The card can no longer be used.");
export const enableGiftCard = toggle(false, "Re-enabled. The card can be used again.");
