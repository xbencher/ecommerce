"use server";

import {
  failed,
  field,
  reach,
  rejected,
  requestContext,
  serverApi,
  STALE_FORM,
  verifyCsrf,
} from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { qrPath, type QrData } from "@repo/auth/qr";
import { redirect } from "next/navigation";
import { z } from "zod";

import { authConfig } from "@/lib/auth";

const token = z.string().regex(/^[A-Za-z0-9_-]{43}$/);
const BAD_LINK =
  "This invitation link is invalid or has expired. Ask an administrator to resend it.";

async function api(): Promise<ReturnType<typeof serverApi>> {
  return serverApi(authConfig, await requestContext());
}

export interface InvitationState extends FormState {
  readonly qr?: QrData;
  readonly secret?: string;
  readonly email?: string;
  readonly name?: string;
}

/** Checks the link and creates the authenticator secret the new admin will scan. */
export async function startInvitation(
  previous: InvitationState,
  form: FormData,
): Promise<InvitationState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = token.safeParse(field(form, "token"));
  if (!input.success) return rejected(previous, BAD_LINK);
  const result = await reach(
    (await api()).POST("/admin/auth/invitation/start", { body: { token: input.data } }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  return {
    attempt: previous.attempt + 1,
    qr: qrPath(result.data.totp.otpauth_uri),
    secret: result.data.totp.secret,
    email: result.data.email,
    name: result.data.full_name,
  };
}

/** Sets the password and confirms the authenticator in one step, then on to sign-in. */
export async function acceptInvitation(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({
      token,
      password: z.string().min(1).max(256),
      confirm: z.string().max(256),
      code: z.string().regex(/^\d{6}$/),
    })
    .safeParse({
      token: field(form, "token"),
      password: field(form, "password"),
      confirm: field(form, "confirm"),
      code: field(form, "code"),
    });
  if (!input.success) return rejected(previous, "Choose a password and enter the 6-digit code.");
  if (input.data.password !== input.data.confirm) {
    return rejected(previous, "The two passwords do not match.");
  }
  const result = await reach(
    (await api()).POST("/admin/auth/invitation/accept", {
      body: { token: input.data.token, password: input.data.password, code: input.data.code },
    }),
  );
  if (result?.response.status !== 204) return failed(previous, result?.error);
  redirect("/login?invited=1");
}
