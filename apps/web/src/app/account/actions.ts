"use server";

import {
  accessToken,
  endSession,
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
  verifyCsrfValue,
} from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { qrPath, type QrData } from "@repo/auth/qr";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { claimGuestWork } from "@/lib/customization";
import { afterSignIn, onSite } from "@/lib/routes";

const email = z.string().trim().min(3).max(254);
const password = z.string().min(1).max(256);
const turnstile = z.string().min(1).max(2048);
const code = z.string().regex(/^\d{6}$/);

async function api(withToken = false): Promise<ReturnType<typeof serverApi>> {
  const token = withToken ? await accessToken(authConfig) : undefined;
  if (withToken && token === undefined) redirect("/account/login");
  return serverApi(authConfig, await requestContext(), token);
}

export async function login(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z.object({ email, password, turnstile }).safeParse({
    email: field(form, "email"),
    password: field(form, "password"),
    turnstile: field(form, TURNSTILE_FIELD),
  });
  if (!input.success) {
    return rejected(previous, "Enter your email and password, and complete the check.");
  }
  const result = await reach(
    (await api()).POST("/auth/login", {
      body: {
        email: input.data.email,
        password: input.data.password,
        turnstile_token: input.data.turnstile,
      },
    }),
  );
  const data = result?.data;
  if (data === undefined) return failed(previous, result?.error);
  const next = afterSignIn(form.get("next"));
  if (data.status === "totp_required") {
    await setPendingLogin(authConfig, data.pending_token);
    redirect(onSite(env.SITE_URL, `/account/login/two-factor?next=${encodeURIComponent(next)}`));
  }
  if (data.status !== "authenticated") return failed(previous, undefined);
  await startSession(authConfig, data.tokens);
  await claimGuestWork(data.tokens.access_token);
  redirect(onSite(env.SITE_URL, next));
}

export async function completeTwoFactor(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const pending = await pendingLogin(authConfig);
  if (pending === undefined) return rejected(previous, "Your sign-in expired. Please start again.");
  const input = code.safeParse(field(form, "code"));
  if (!input.success) return rejected(previous, "Enter the 6-digit code from your app.");
  const result = await reach(
    (await api()).POST("/auth/login/totp", {
      body: { pending_token: pending, code: input.data },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  await startSession(authConfig, result.data.tokens);
  await claimGuestWork(result.data.tokens.access_token);
  redirect(onSite(env.SITE_URL, afterSignIn(form.get("next"))));
}

export async function signup(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({ full_name: z.string().trim().min(1).max(120), email, password, turnstile })
    .safeParse({
      full_name: field(form, "full_name"),
      email: field(form, "email"),
      password: field(form, "password"),
      turnstile: field(form, TURNSTILE_FIELD),
    });
  if (!input.success) return rejected(previous, "Fill in every field and complete the check.");
  const result = await reach(
    (await api()).POST("/auth/signup", {
      body: {
        full_name: input.data.full_name,
        email: input.data.email,
        password: input.data.password,
        turnstile_token: input.data.turnstile,
      },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  redirect("/account/login?created=1");
}

export async function signOut(form: FormData): Promise<void> {
  if (await verifyCsrf(authConfig, form)) await endSession(authConfig);
  redirect("/");
}

export async function changePassword(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({ current: password, next: password })
    .safeParse({ current: field(form, "current_password"), next: field(form, "new_password") });
  if (!input.success) return rejected(previous, "Enter your current and new password.");
  const result = await reach(
    (await api(true)).POST("/auth/password", {
      body: { current_password: input.data.current, new_password: input.data.next },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  await startSession(authConfig, result.data);
  return {
    attempt: previous.attempt + 1,
    notice: "Password changed. Every other device has been signed out.",
  };
}

export interface TotpSetupState extends FormState {
  readonly qr?: QrData;
  readonly secret?: string;
}

export async function beginTotpSetup(
  previous: TotpSetupState,
  form: FormData,
): Promise<TotpSetupState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = password.safeParse(field(form, "password"));
  if (!input.success) return rejected(previous, "Enter your password to continue.");
  const result = await reach(
    (await api(true)).POST("/auth/totp/setup", { body: { password: input.data } }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  return {
    attempt: previous.attempt + 1,
    qr: qrPath(result.data.otpauth_uri),
    secret: result.data.secret,
  };
}

export async function enableTotp(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = code.safeParse(field(form, "code"));
  if (!input.success) return rejected(previous, "Enter the 6-digit code from your app.");
  const result = await reach(
    (await api(true)).POST("/auth/totp/enable", { body: { code: input.data } }),
  );
  if (result?.response.ok !== true) return failed(previous, result?.error);
  revalidatePath("/account/security");
  return { attempt: previous.attempt + 1, notice: "Two-step verification is on." };
}

export async function disableTotp(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z
    .object({ password, code })
    .safeParse({ password: field(form, "password"), code: field(form, "code") });
  if (!input.success) return rejected(previous, "Enter your password and a current code.");
  const result = await reach(
    (await api(true)).POST("/auth/totp/disable", {
      body: { password: input.data.password, code: input.data.code },
    }),
  );
  if (result?.response.ok !== true) return failed(previous, result?.error);
  revalidatePath("/account/security");
  return { attempt: previous.attempt + 1, notice: "Two-step verification is off." };
}

const linkToken = z.string().regex(/^[A-Za-z0-9_-]{43}$/);

/** Step 1 of a forgotten password: the same answer whether or not the address has an account. */
export async function requestRecovery(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z.object({ email, turnstile }).safeParse({
    email: field(form, "email"),
    turnstile: field(form, TURNSTILE_FIELD),
  });
  if (!input.success) return rejected(previous, "Enter your email and complete the check.");
  const result = await reach(
    (await api()).POST("/auth/password/recovery", {
      body: { email: input.data.email, turnstile_token: input.data.turnstile },
    }),
  );
  if (result?.data === undefined) return failed(previous, result?.error);
  return {
    attempt: previous.attempt + 1,
    notice:
      "If an account uses that address, we have emailed it a link to choose a new password. " +
      "The link works for one hour.",
  };
}

/** Step 2: a new password from the emailed link. Every session ends; sign in again after. */
export async function resetPassword(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = z.object({ token: linkToken, next: password }).safeParse({
    token: field(form, "token"),
    next: field(form, "new_password"),
  });
  if (!input.success) return rejected(previous, "Open the link from your email, then try again.");
  const result = await reach(
    (await api()).POST("/auth/password/reset", {
      body: { token: input.data.token, new_password: input.data.next },
    }),
  );
  if (result?.response.ok !== true) return failed(previous, result?.error);
  await endSession(authConfig);
  redirect("/account/login?reset=1");
}

/** Confirms the address from the emailed link (called once by the verify page). */
export async function verifyEmail(csrf: string, token: string): Promise<{ readonly ok: boolean }> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return { ok: false };
  const parsed = linkToken.safeParse(token);
  if (!parsed.success) return { ok: false };
  const result = await reach(
    (await api()).POST("/auth/email/verify", { body: { token: parsed.data } }),
  );
  return { ok: result?.response.ok === true };
}

export async function resendVerification(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const result = await reach((await api(true)).POST("/auth/email/verification"));
  if (result?.data === undefined) return failed(previous, result?.error);
  return { attempt: previous.attempt + 1, notice: "We have sent you a new link." };
}
