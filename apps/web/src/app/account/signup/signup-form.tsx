"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Turnstile } from "@repo/auth/turnstile";
import { Button, Input } from "@repo/ui";
import Link from "next/link";
import { useActionState, type ReactNode } from "react";

import { signup } from "../actions.ts";

export interface SignupFormProps {
  readonly csrf: string;
  readonly siteKey: string;
}

export function SignupForm({ csrf, siteKey }: SignupFormProps): ReactNode {
  const [state, action, pending] = useActionState(signup, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <Input label="Full name" name="full_name" autoComplete="name" maxLength={120} required />
      <Input label="Email" name="email" type="email" autoComplete="email" required />
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={128}
        hint="At least 12 characters. A short phrase is easier to remember."
        required
      />
      <Turnstile siteKey={siteKey} action="customer-signup" resetKey={state.attempt} />
      <Button type="submit" loading={pending} fullWidth>
        Create account
      </Button>
      <p className="text-fg-muted">
        Already have an account?{" "}
        <Link href="/account/login" className="text-fg underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </form>
  );
}
