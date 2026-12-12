"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { checked, mutate, optional, text } from "@/lib/mutation";

/** Customer care as the signed-in admin: profile fixes, private notes, blocking. */

const uuid = z.uuid();

export async function updateCustomer(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      full_name: z.string().min(1).max(120),
      phone: z
        .string()
        .regex(/^\+?[0-9 ()-]{7,20}$/)
        .nullable(),
    }),
    read: (f) => ({ full_name: text(f, "full_name"), phone: optional(f, "phone") }),
    invalid: "Enter a name and, if you add one, a phone number of 7 to 20 digits.",
    call: (api, body) =>
      api.PATCH("/admin/customers/{customer_id}", {
        params: { path: { customer_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`/customers/${id}`, "/customers"],
  });
}

export async function addNote(id: string, previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ body: z.string().min(1).max(2000) }),
    read: (f) => ({ body: text(f, "body") }),
    invalid: "Write a note of up to 2,000 characters.",
    call: (api, body) =>
      api.POST("/admin/customers/{customer_id}/notes", {
        params: { path: { customer_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`/customers/${id}`],
    notice: "Note added.",
  });
}

export async function setBlocked(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  const blocked = checked(form, "blocked");
  return mutate(previous, form, {
    schema: z.object({ blocked: z.boolean(), reason: z.string().min(3).max(300) }),
    read: (f) => ({ blocked, reason: text(f, "reason") }),
    invalid: "Say why, in a few words (kept as a note on the customer).",
    call: (api, body) =>
      api.POST("/admin/customers/{customer_id}/block", {
        params: { path: { customer_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`/customers/${id}`, "/customers"],
    notice: blocked ? "Blocked and signed out everywhere." : "Unblocked.",
  });
}
