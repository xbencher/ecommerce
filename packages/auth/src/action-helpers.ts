import "server-only";

import { errorMessage } from "./errors.ts";
import type { FormState } from "./forms.tsx";

export const TURNSTILE_FIELD = "cf-turnstile-response";

export function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

export function failed(previous: FormState, error: unknown): FormState {
  return { attempt: previous.attempt + 1, error: errorMessage(error) };
}

export function rejected(previous: FormState, message: string): FormState {
  return { attempt: previous.attempt + 1, error: message };
}

export const STALE_FORM = "This form has expired. Reload the page and try again.";

/** openapi-fetch throws when the API is unreachable; treat that as an ordinary failure. */
export async function reach<T>(request: Promise<T>): Promise<T | undefined> {
  try {
    return await request;
  } catch {
    return undefined;
  }
}
