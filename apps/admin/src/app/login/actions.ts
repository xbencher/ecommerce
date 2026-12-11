"use server";

import {
  failed,
  field,
  pendingLogin,
  reach,
  rejected,
  requestContext,
  serverApi,
  setPendingLogin,
  STALE_FORM,
  startSession,
  TURNSTILE_FIELD,
  verifyCsrf,
} from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { qrPath, type QrData } from "@repo/auth/qr";
import { redirect } from "next/navigation";
import { z } from "zod";

import { authConfig } from "@/lib/auth";

const code = z.string().regex(/^\d{6}$/);
const EXPIRED = "Your sign-in expired. Please start again.";

async function api(): Promise<ReturnType<typeof serverApi>> {
  return serverApi(authConfig, await requestContext());
}

export async function login(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({
      email: z.string().trim().min(3).max(254),
      password: z.string().min(1).max(256),
      turnstile: z.string().min(1).max(2048),
    })
    .safeParse({
      email: field(form, "email"),
      password: field(form, "password"),
      turnstile: field(form, TURNSTILE_FIELD),
    });
  if (!input.success) {
    return rejected(previous, "Enter your email and password, and complete the check.");
  }
  const result = await reach(
    (await api()).POST("/admin/auth/login", {
      body: {
        email: input.data.email,
        password: input.data.password,
        turnstile_token: input.data.turnstile,
      },
    }),
  );
  const data = result?.data;
  if (data === undefined) return failed(previous, result?.error);
  if (data.status === "authenticated") return failed(previous, undefined); // never for admins
  await setPendingLogin(authConfig, data.pending_token);
  redirect(data.status === "totp_required" ? "/login/two-factor" : "/login/setup-two-factor");
}

export async function verifyCode(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const pending = await pendingLogin(authConfig);
  if (pending === undefined) return rejected(previous, EXPIRED);
  const input = code.safeParse(field(form, "code"));
  if (!input.success) return rejected(previous, "Enter the 6-digit code from your app.");
  const result = await reach(
    (await api()).POST("/admin/auth/totp/verify", {
      body: { pending_token: pending, code: input.data },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  await startSession(authConfig, result.data.tokens);
  redirect("/");
}

export interface EnrolmentState extends FormState {
  readonly qr?: QrData;
  readonly secret?: string;
}

export async function beginEnrolment(
  previous: EnrolmentState,
  form: FormData,
): Promise<EnrolmentState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const pending = await pendingLogin(authConfig);
  if (pending === undefined) return rejected(previous, EXPIRED);
  const result = await reach(
    (await api()).POST("/admin/auth/totp/setup", { body: { pending_token: pending } }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  return {
    attempt: previous.attempt + 1,
    qr: qrPath(result.data.otpauth_uri),
    secret: result.data.secret,
  };
}

export async function completeEnrolment(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const pending = await pendingLogin(authConfig);
  if (pending === undefined) return rejected(previous, EXPIRED);
  const input = code.safeParse(field(form, "code"));
  if (!input.success) return rejected(previous, "Enter the 6-digit code from your app.");
  const result = await reach(
    (await api()).POST("/admin/auth/totp/enroll", {
      body: { pending_token: pending, code: input.data },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  await startSession(authConfig, result.data.tokens);
  redirect("/");
}
