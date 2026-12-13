"use server";

import { rejected } from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { adminApi } from "@/lib/admin-api";
import { toPaise } from "@/lib/money-input";
import { mutate, optional, text, whole } from "@/lib/mutation";

import { readZones, zoneConflict } from "./zones.ts";

/** Store settings as the signed-in admin, one section at a time, each with its version. */

const version = z.iso.datetime({ offset: true }).nullable();
const SETTINGS = "/settings";

function paise(form: FormData, name: string): number {
  return toPaise(text(form, name)) ?? Number.NaN;
}

function versionOf(form: FormData): string | null {
  return optional(form, "version");
}

export async function saveContact(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      value: z.object({
        support_email: z.email().max(254),
        support_phone: z
          .string()
          .regex(/^\+?[0-9 ]{8,20}$/)
          .nullable(),
      }),
      version,
    }),
    read: (f) => ({
      value: {
        support_email: text(f, "support_email"),
        support_phone: optional(f, "support_phone"),
      },
      version: versionOf(f),
    }),
    invalid: "Enter a support email address and, if you add one, a phone number of 8 to 20 digits.",
    call: (api, body) => api.PUT("/admin/settings/contact", { body }),
    revalidate: [SETTINGS],
  });
}

export async function saveLegalEntity(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      value: z.object({
        legal_name: z.string().min(2).max(120),
        gstin: z.string().regex(/^[0-9]{2}[A-Z0-9]{13}$/),
        address_lines: z.array(z.string().min(1).max(120)).min(1).max(4),
        city: z.string().min(1).max(80),
        state_code: z.string().regex(/^[0-9]{2}$/),
        postcode: z.string().regex(/^[1-9][0-9]{5}$/),
        email: z.email().max(254),
      }),
      version,
    }),
    read: (f) => ({
      value: {
        legal_name: text(f, "legal_name"),
        gstin: text(f, "gstin").toUpperCase(),
        address_lines: text(f, "address")
          .split("\n")
          .map((line) => line.trim())
          .filter((line) => line !== ""),
        city: text(f, "city"),
        state_code: text(f, "state_code"),
        postcode: text(f, "postcode"),
        email: text(f, "email"),
      },
      version: versionOf(f),
    }),
    invalid:
      "Check the legal entity: a 15-character GSTIN, one to four address lines, a 2-digit state code and a 6-digit PIN code.",
    call: (api, body) => api.PUT("/admin/settings/legal-entity", { body }),
    revalidate: [SETTINGS],
  });
}

export async function saveShipping(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z
      .object({
        value: z.object({
          flat_rate_minor: z.int().min(0).max(10_000_000),
          free_over_minor: z.int().min(0).max(10_000_000).nullable(),
          transit_days_min: z.int().min(0).max(30),
          transit_days_max: z.int().min(0).max(60),
        }),
        version,
      })
      .refine((s) => s.value.transit_days_min <= s.value.transit_days_max),
    read: (f) => ({
      value: {
        flat_rate_minor: paise(f, "flat_rate"),
        free_over_minor: text(f, "free_over") === "" ? null : paise(f, "free_over"),
        transit_days_min: whole(f, "transit_days_min"),
        transit_days_max: whole(f, "transit_days_max"),
      },
      version: versionOf(f),
    }),
    invalid: "Enter amounts in rupees and delivery days as whole numbers, fewest first.",
    call: (api, body) => api.PUT("/admin/settings/shipping", { body }),
    revalidate: [SETTINGS],
  });
}

const zone = z
  .object({
    name: z.string().min(1).max(60),
    states: z.array(z.string().regex(/^[0-9]{2}$/)).min(1),
    flat_rate_minor: z.int().min(0).max(10_000_000),
    free_over_minor: z.int().min(0).max(10_000_000).nullable(),
    transit_days_min: z.int().min(0).max(30),
    transit_days_max: z.int().min(0).max(60),
  })
  .refine((value) => value.transit_days_min <= value.transit_days_max);

export async function saveShippingZones(previous: FormState, form: FormData): Promise<FormState> {
  const zones = readZones(form);
  if (zoneConflict(zones, (code) => code) !== null) {
    // Only on a conflict: the API's state names, so the message says "Assam", not "18".
    const { data } = await (await adminApi()).GET("/admin/settings");
    const names = new Map((data?.gst_states ?? []).map((state) => [state.code, state.name]));
    const conflict = zoneConflict(zones, (code) => names.get(code) ?? code);
    if (conflict !== null) return rejected(previous, conflict);
  }
  return mutate(previous, form, {
    schema: z.object({ value: z.object({ zones: z.array(zone).max(20) }), version }),
    read: (f) => ({ value: { zones }, version: versionOf(f) }),
    invalid:
      "Each zone needs a name, at least one state, amounts in rupees and delivery days as whole numbers, fewest first (20 zones at most).",
    call: (api, body) => api.PUT("/admin/settings/shipping-zones", { body }),
    revalidate: [SETTINGS],
  });
}

export async function saveCheckout(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      value: z.object({
        gift_wrap_minor: z.int().min(0).max(10_000_000),
        payment_window_minutes: z.int().min(10).max(120),
      }),
      version,
    }),
    read: (f) => ({
      value: {
        gift_wrap_minor: paise(f, "gift_wrap"),
        payment_window_minutes: whole(f, "payment_window_minutes"),
      },
      version: versionOf(f),
    }),
    invalid: "Enter the gift wrap price in rupees and a payment window of 10 to 120 minutes.",
    call: (api, body) => api.PUT("/admin/settings/checkout", { body }),
    revalidate: [SETTINGS],
  });
}

export async function saveModeration(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      value: z.object({ extra_terms: z.array(z.string().regex(/^[a-z]{2,40}$/)).max(500) }),
      version,
    }),
    read: (f) => ({
      value: {
        extra_terms: [
          ...new Set(
            text(f, "extra_terms")
              .toLowerCase()
              .split(/[\s,]+/)
              .filter((term) => term !== ""),
          ),
        ],
      },
      version: versionOf(f),
    }),
    invalid: "Words only: 2 to 40 letters each, separated by commas or new lines, up to 500.",
    call: (api, body) => api.PUT("/admin/settings/moderation", { body }),
    revalidate: [SETTINGS],
  });
}
