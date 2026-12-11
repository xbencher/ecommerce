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
import { toPaise } from "@/lib/money-input";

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
  readonly notice?: string;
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
  return { attempt: previous.attempt + 1, notice: spec.notice ?? "Saved." };
}

// ---------------------------------------------------------------- reading form fields

export function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

/** Empty means "not set": null, so PATCH clears the field. */
export function optional(form: FormData, name: string): string | null {
  const value = text(form, name);
  return value === "" ? null : value;
}

export function checked(form: FormData, name: string): boolean {
  return form.get(name) === "on";
}

export function all(form: FormData, name: string): string[] {
  return form.getAll(name).filter((value): value is string => typeof value === "string");
}

/** A rupee field: absent when the admin cannot see prices, null when left empty. */
export function money(form: FormData, field: string): number | null | undefined {
  if (!form.has(field)) return undefined;
  const value = text(form, field);
  if (value === "") return null;
  return toPaise(value) ?? Number.NaN;
}

/** A whole number typed into a field; NaN (refused by the schema) when it is not one. */
export function whole(form: FormData, field: string): number {
  const value = text(form, field);
  return /^\d{1,9}$/.test(value) ? Number(value) : Number.NaN;
}
