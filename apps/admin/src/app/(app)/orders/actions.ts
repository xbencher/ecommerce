"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { money, mutate, optional, text } from "@/lib/mutation";

/**
 * Order operations as the signed-in admin. Every call names the state the admin was looking
 * at (`expected_status`), so two people acting on one order never overwrite each other.
 */

const uuid = z.uuid();
const status = z.enum([
  "pending_payment",
  "paid",
  "design_review",
  "in_production",
  "quality_check",
  "shipped",
  "delivered",
  "cancelled",
  "returned",
  "refunded",
]);
const reviewStatus = z.enum([
  "awaiting_review",
  "proof_sent",
  "changes_requested",
  "approved",
  "rejected",
]);
const note = z.string().max(500).nullable();
const reason = z.string().min(5).max(500);
// Refunds to a gift card keep shorter notes (they also go on the card's ledger).
const cardReason = z.string().min(5).max(300);
const cardNote = z.string().max(300).nullable();
const message = z.string().min(1).max(1000).nullable();

function orderPaths(id: string): string[] {
  return [`/orders/${id}`, "/orders", "/designs", "/refunds"];
}

export async function changeStatus(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, target: status, expected: status, note }),
    read: (f) => ({
      id,
      target: text(f, "target"),
      expected: text(f, "expected_status"),
      note: optional(f, "note"),
    }),
    invalid: "Choose a step and, where asked, add a note (up to 500 characters).",
    call: (api, input) =>
      api.POST("/admin/orders/{order_id}/status", {
        params: { path: { order_id: input.id } },
        body: { target: input.target, expected_status: input.expected, note: input.note },
      }),
    revalidate: orderPaths(id),
    notice: "Order updated.",
  });
}

export async function shipOrder(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({
      id: uuid,
      expected: status,
      carrier: z.string().min(2).max(60),
      tracking: z.string().regex(/^[A-Za-z0-9-]{4,60}$/),
      url: z
        .url({ protocol: /^https$/ })
        .max(500)
        .nullable(),
    }),
    read: (f) => ({
      id,
      expected: text(f, "expected_status"),
      carrier: text(f, "carrier"),
      tracking: text(f, "tracking_number"),
      url: optional(f, "tracking_url"),
    }),
    invalid: "Enter the carrier, a tracking number (letters, digits, dashes) and an https link.",
    call: (api, input) =>
      api.POST("/admin/orders/{order_id}/ship", {
        params: { path: { order_id: input.id } },
        body: {
          expected_status: input.expected,
          carrier: input.carrier,
          tracking_number: input.tracking,
          tracking_url: input.url,
        },
      }),
    revalidate: orderPaths(id),
    notice: "Shipped. The invoice is issued and the customer has been told.",
  });
}

export async function requestRefund(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, amount: z.int().min(1).max(100_000_000), reason }),
    read: (f) => ({ id, amount: money(f, "amount"), reason: text(f, "reason") }),
    invalid: "Enter an amount in rupees and a reason (at least 5 characters).",
    call: (api, input) =>
      api.POST("/admin/orders/{order_id}/refunds", {
        params: { path: { order_id: input.id } },
        body: { amount_minor: input.amount, reason: input.reason },
      }),
    revalidate: orderPaths(id),
    notice: "Refund requested. Someone with refund approval must now approve it.",
  });
}

export async function approveRefund(previous: FormState, form: FormData): Promise<FormState> {
  const orderId = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, note }),
    read: (f) => ({ id: text(f, "refund_id"), note: optional(f, "note") }),
    invalid: "Notes are limited to 500 characters.",
    call: (api, input) =>
      api.POST("/admin/refunds/{refund_id}/approve", {
        params: { path: { refund_id: input.id } },
        body: { note: input.note },
      }),
    revalidate: orderPaths(orderId),
    notice: "Approved and sent to the payment provider.",
  });
}

export async function rejectRefund(previous: FormState, form: FormData): Promise<FormState> {
  const orderId = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, note: reason }),
    read: (f) => ({ id: text(f, "refund_id"), note: text(f, "note") }),
    invalid: "Say why the refund is rejected (at least 5 characters).",
    call: (api, input) =>
      api.POST("/admin/refunds/{refund_id}/reject", {
        params: { path: { refund_id: input.id } },
        body: { note: input.note },
      }),
    revalidate: orderPaths(orderId),
    notice: "Rejected.",
  });
}

// ---------------------------------------------------------------- refunds to a gift card

export async function requestCardRestore(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({
      id: uuid,
      amount: z.int().min(1).max(10_000_000),
      reason: cardReason,
    }),
    read: (f) => ({ id, amount: money(f, "amount"), reason: text(f, "reason") }),
    invalid: "Enter an amount in rupees and a reason (at least 5 characters).",
    call: (api, input) =>
      api.POST("/admin/orders/{order_id}/gift-card/restores", {
        params: { path: { order_id: input.id } },
        body: { amount_minor: input.amount, reason: input.reason },
      }),
    revalidate: orderPaths(id),
    notice: "Requested. Someone with refund approval must now approve it.",
  });
}

export async function approveCardRestore(previous: FormState, form: FormData): Promise<FormState> {
  const orderId = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, note: cardNote }),
    read: (f) => ({ id: text(f, "restore_id"), note: optional(f, "note") }),
    invalid: "Notes are limited to 300 characters.",
    call: (api, input) =>
      api.POST("/admin/gift-card-restores/{restore_id}/approve", {
        params: { path: { restore_id: input.id } },
        body: { note: input.note },
      }),
    revalidate: orderPaths(orderId),
    notice: "Approved. The amount is back on the gift card.",
  });
}

export async function rejectCardRestore(previous: FormState, form: FormData): Promise<FormState> {
  const orderId = text(form, "order_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, note: cardReason }),
    read: (f) => ({ id: text(f, "restore_id"), note: text(f, "note") }),
    invalid: "Say why it is rejected (at least 5 characters).",
    call: (api, input) =>
      api.POST("/admin/gift-card-restores/{restore_id}/reject", {
        params: { path: { restore_id: input.id } },
        body: { note: input.note },
      }),
    revalidate: orderPaths(orderId),
    notice: "Rejected.",
  });
}

type ReviewAction = "proof" | "reject" | "messages" | "redraw";

function reviewAction(kind: ReviewAction, notice: string, invalid: string) {
  return async (previous: FormState, form: FormData): Promise<FormState> => {
    const id = text(form, "review_id");
    const orderId = text(form, "order_id");
    return mutate(previous, form, {
      schema: z.object({
        id: uuid,
        expected: reviewStatus,
        message: kind === "reject" || kind === "messages" ? message.unwrap() : message,
      }),
      read: (f) => ({
        id,
        expected: text(f, "expected_status"),
        message: optional(f, "message"),
      }),
      invalid,
      call: (api, input) => {
        const init = {
          params: { path: { review_id: input.id } },
          body: { expected_status: input.expected, message: input.message },
        };
        switch (kind) {
          case "proof":
            return api.POST("/admin/designs/{review_id}/proof", init);
          case "reject":
            return api.POST("/admin/designs/{review_id}/reject", init);
          case "messages":
            return api.POST("/admin/designs/{review_id}/messages", init);
          case "redraw":
            return api.POST("/admin/designs/{review_id}/redraw", init);
        }
      },
      revalidate: [`/designs/${id}`, ...orderPaths(orderId)],
      notice,
    });
  };
}

export const sendProof = reviewAction(
  "proof",
  "Proof sent to the customer.",
  "Messages are limited to 1,000 characters.",
);
export const rejectDesign = reviewAction(
  "reject",
  "Design rejected; the customer has been told why.",
  "Explain to the customer why the design cannot be made.",
);
export const messageCustomer = reviewAction(
  "messages",
  "Message sent.",
  "Write a message (up to 1,000 characters).",
);
export const redrawDesign = reviewAction(
  "redraw",
  "Queued: the proof and print file will be drawn again shortly.",
  "Messages are limited to 1,000 characters.",
);
