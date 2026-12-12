"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { mutate, text } from "@/lib/mutation";

/** Inventory as the signed-in admin: counted stock changes, thresholds, raw materials. */

const uuid = z.uuid();
const signed = z.int().min(-1_000_000).max(1_000_000);
const count = z.int().min(0).max(1_000_000);

function integer(form: FormData, name: string): number {
  const value = text(form, name);
  return /^-?\d{1,7}$/.test(value) ? Number(value) : Number.NaN;
}

export async function recordMovement(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "item_id");
  return mutate(previous, form, {
    schema: z.object({
      id: uuid,
      reason: z.enum(["receipt", "adjustment", "damage"]),
      delta: signed.refine((value) => value !== 0),
      note: z.string().min(3).max(500),
    }),
    read: (f) => ({
      id,
      reason: text(f, "reason"),
      delta: integer(f, "delta"),
      note: text(f, "note"),
    }),
    invalid: "Choose a reason, enter a non-zero quantity and say what happened.",
    call: (api, input) =>
      api.POST("/admin/inventory/{item_id}/movements", {
        params: { path: { item_id: input.id } },
        body: { reason: input.reason, delta: input.delta, note: input.note },
      }),
    revalidate: [`/inventory/${id}`, "/inventory"],
    notice: "Recorded.",
  });
}

export async function setThreshold(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "item_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid, threshold: count }),
    read: (f) => ({ id, threshold: integer(f, "low_stock_threshold") }),
    invalid: "Enter a whole number, 0 or more.",
    call: (api, input) =>
      api.PUT("/admin/inventory/{item_id}/threshold", {
        params: { path: { item_id: input.id } },
        body: { low_stock_threshold: input.threshold },
      }),
    revalidate: [`/inventory/${id}`, "/inventory"],
    notice: "Threshold saved.",
  });
}

export async function createMaterial(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      code: z
        .string()
        .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
        .min(2)
        .max(64),
      name: z.string().min(2).max(120),
      unit: z.enum(["meter", "square_meter", "gram", "piece"]),
      threshold: count,
    }),
    read: (f) => ({
      code: text(f, "code"),
      name: text(f, "name"),
      unit: text(f, "unit"),
      threshold: integer(f, "low_stock_threshold"),
    }),
    invalid: "Enter a code (lowercase letters, digits, dashes), a name, a unit and a threshold.",
    call: (api, input) =>
      api.POST("/admin/inventory/materials", {
        body: {
          code: input.code,
          name: input.name,
          unit: input.unit,
          low_stock_threshold: input.threshold,
        },
      }),
    revalidate: ["/inventory"],
    notice: "Material added. Record a receipt to give it stock.",
  });
}
