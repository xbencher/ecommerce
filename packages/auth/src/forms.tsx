import type { ReactNode } from "react";

import { CSRF_FIELD } from "./csrf-field.ts";

export { CSRF_FIELD };

/** Result of an auth Server Action, consumed with `useActionState`. */
export interface FormState {
  /** Increments on every submission so the Turnstile widget issues a fresh token. */
  readonly attempt: number;
  readonly error?: string;
  readonly notice?: string;
}

export const initialFormState: FormState = { attempt: 0 };

export function CsrfField({ token }: { readonly token: string }): ReactNode {
  return <input type="hidden" name={CSRF_FIELD} value={token} />;
}

export function FormAlert({ state }: { readonly state: FormState }): ReactNode {
  if (state.error !== undefined) {
    return (
      <p role="alert" className="border border-error px-4 py-3 text-error">
        {state.error}
      </p>
    );
  }
  if (state.notice !== undefined) {
    return (
      <p role="status" className="border border-success px-4 py-3 text-success">
        {state.notice}
      </p>
    );
  }
  return null;
}
