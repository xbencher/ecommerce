"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Turnstile } from "@repo/auth/turnstile";
import { Button, Input } from "@repo/ui";
import Link from "next/link";
import { useActionState, type ReactNode } from "react";

import { login } from "../actions.ts";

export interface LoginFormProps {
  readonly csrf: string;
  readonly siteKey: string;
  readonly notice: string | undefined;
  /** Same-site path to return to after signing in. */
  readonly next: string;
}

export function LoginForm({ csrf, siteKey, notice, next }: LoginFormProps): ReactNode {
  const [state, action, pending] = useActionState(
    login,
    notice === undefined ? initialFormState : { ...initialFormState, notice },
  );
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <input type="hidden" name="next" value={next} />
      <FormAlert state={state} />
      <Input label="Email" name="email" type="email" autoComplete="email" required />
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="current-password"
        required
      />
      <Turnstile siteKey={siteKey} action="customer-login" resetKey={state.attempt} />
      <Button type="submit" loading={pending} fullWidth>
        Sign in
      </Button>
      <p className="text-fg-muted">
        New here?{" "}
        <Link href="/account/signup" className="text-fg underline underline-offset-4">
          Create an account
        </Link>
      </p>
      <p className="text-fg-muted">
        <Link href="/account/forgot-password" className="text-fg underline underline-offset-4">
          Forgotten your password?
        </Link>
      </p>
    </form>
  );
}
