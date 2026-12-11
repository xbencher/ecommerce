import "server-only";

import { timingSafeEqual } from "node:crypto";

import { cookies } from "next/headers";

import { cookieNames, type AuthConfig } from "./config.ts";
import { CSRF_FIELD } from "./csrf-field.ts";

export { CSRF_FIELD };

/**
 * The token the proxy placed in this browser's cookie; rendered into every form. Server
 * Actions already reject cross-origin posts (Origin vs Host); this second check means a
 * forged request also needs a value only the genuine page could have read.
 */
export async function csrfToken(config: AuthConfig): Promise<string> {
  return (await cookies()).get(cookieNames(config).csrf)?.value ?? "";
}

export async function verifyCsrf(config: AuthConfig, form: FormData): Promise<boolean> {
  return verifyCsrfValue(config, form.get(CSRF_FIELD));
}

/** The same check for a token sent another way: a Server Action argument or a header. */
export async function verifyCsrfValue(config: AuthConfig, submitted: unknown): Promise<boolean> {
  const expected = await csrfToken(config);
  if (typeof submitted !== "string" || expected === "" || submitted.length !== expected.length) {
    return false;
  }
  return timingSafeEqual(Buffer.from(submitted), Buffer.from(expected));
}
