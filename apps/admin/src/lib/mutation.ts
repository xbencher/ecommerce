import "server-only";

import type { ApiClient } from "@repo/api-client";
import { failed, reach, rejected, STALE_FORM, verifyCsrf } from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import type { Route } from "next";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import type { z } from "zod";

import { adminApi } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

interface Outcome<D> {
  readonly data?: D;
  readonly error?: unknown;
  readonly response: Response;
}

export interface MutationSpec<I, D, R extends string = string> {
  /** Validates what `read` pulled out of the form. */
  readonly schema: z.ZodType<I>;
  readonly read: (form: FormData) => unknown;
  /** Shown when the form does not validate. */
  readonly invalid: string;
  readonly call: (api: ApiClient, input: I) => Promise<Outcome<D>>;
  /** Admin pages that show what changed. */
  readonly revalidate: readonly string[];
  /** Shown after success; built from the response when it carries something to show once. */
  readonly notice?: string | ((data: D) => string);
  /** Where to go after success, from the response (e.g. the new product's editor). */
  readonly next?: (data: D) => Route<R>;
  /** Where to go after success when the response has no body (deletes). */
  readonly redirectTo?: Route;
}

/**
 * One admin catalog Server Action: CSRF, validation, the API call as the signed-in admin,
 * then revalidation. API errors carry messages written for the admin and are shown as-is.
 */
export async function mutate<I, D, R extends string = string>(
  previous: FormState,
  form: FormData,
  spec: MutationSpec<I, D, R>,
): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const input = spec.schema.safeParse(spec.read(form));
  if (!input.success) return rejected(previous, spec.invalid);
  const result = await reach(spec.call(await adminApi(), input.data));
  if (result === undefined) return failed(previous, undefined);
  if (result.response.status === 401) redirect("/login");
  if (result.error !== undefined || (result.data === undefined && result.response.status !== 204)) {
    return failed(previous, result.error);
  }
  for (const path of spec.revalidate) revalidatePath(path);
  if (spec.next !== undefined && result.data !== undefined) redirect(spec.next(result.data));
  if (spec.redirectTo !== undefined) redirect(spec.redirectTo);
  const { notice } = spec;
  const said =
    typeof notice === "function"
      ? result.data === undefined
        ? "Saved."
        : notice(result.data)
      : (notice ?? "Saved.");
  return { attempt: previous.attempt + 1, notice: said };
}

// ---------------------------------------------------------------- reading form fields

export { all, checked, money, optional, text, whole } from "./form-fields.ts";
