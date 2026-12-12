import { errorCode, errorMessage } from "@repo/auth";

/** What a Server Action called from client code returns: data, or a message for the shopper. */
export type ActionResult<T> =
  | { readonly ok: true; readonly data: T }
  | {
      readonly ok: false;
      readonly message: string;
      /** The API's problem code, when it answered with one. */
      readonly code?: string;
      readonly signIn?: true;
    };

export const STALE = "This page has expired. Reload it to carry on.";
export const UNREACHABLE = "We couldn't reach the atelier just now. Please try again.";

export function refused<T>(message: string): ActionResult<T> {
  return { ok: false, message };
}

interface Outcome<T> {
  readonly data?: T;
  readonly error?: unknown;
}

/** An API call's outcome (`undefined` when it never answered) as an ActionResult. */
export function settle<T>(result: Outcome<T> | undefined): ActionResult<T> {
  if (result === undefined) return refused(UNREACHABLE);
  if (result.data === undefined) {
    const code = errorCode(result.error);
    const message = errorMessage(result.error);
    return code === undefined ? { ok: false, message } : { ok: false, message, code };
  }
  return { ok: true, data: result.data };
}
