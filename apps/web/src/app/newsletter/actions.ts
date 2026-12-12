"use server";

import {
  failed,
  field,
  reach,
  rejected,
  requestContext,
  serverApi,
  STALE_FORM,
  TURNSTILE_FIELD,
  verifyCsrf,
  verifyCsrfValue,
} from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { authConfig } from "@/lib/auth";

import { SIGNED_LINK } from "./link-token.ts";

async function api(): Promise<ReturnType<typeof serverApi>> {
  return serverApi(authConfig, await requestContext());
}

/**
 * Double opt-in, step 1. The answer is the same whether or not the address is already on the
 * list, so the form cannot be used to learn who subscribes.
 */
export async function subscribe(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({
      email: z.string().trim().min(3).max(254),
      consent: z.literal("yes"),
      turnstile: z.string().min(1).max(2048),
    })
    .safeParse({
      email: field(form, "email"),
      consent: field(form, "consent"),
      turnstile: field(form, TURNSTILE_FIELD),
    });
  if (!input.success) {
    return rejected(previous, "Enter your email, tick the box to agree, and complete the check.");
  }
  const result = await reach(
    (await api()).POST("/newsletter/subscribe", {
      body: {
        email: input.data.email,
        consent: true,
        turnstile_token: input.data.turnstile,
        source: "footer",
      },
    }),
  );
  if (result?.response.ok !== true) return failed(previous, result?.error);
  return {
    attempt: previous.attempt + 1,
    notice:
      "Almost done: we have emailed you a link to confirm. You will not hear from us until you " +
      "press it.",
  };
}

/** Steps from the emailed links; they run when the visitor presses the button, not on load. */
async function follow(
  csrf: string,
  token: string,
  path: "/newsletter/confirm" | "/newsletter/unsubscribe",
): Promise<{ readonly ok: boolean }> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return { ok: false };
  const parsed = z.string().regex(SIGNED_LINK).safeParse(token);
  if (!parsed.success) return { ok: false };
  const result = await reach((await api()).POST(path, { body: { token: parsed.data } }));
  return { ok: result?.response.ok === true };
}

export async function confirmSubscription(
  csrf: string,
  token: string,
): Promise<{ readonly ok: boolean }> {
  return follow(csrf, token, "/newsletter/confirm");
}

export async function unsubscribe(csrf: string, token: string): Promise<{ readonly ok: boolean }> {
  return follow(csrf, token, "/newsletter/unsubscribe");
}
