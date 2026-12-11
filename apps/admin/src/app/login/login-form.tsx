"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Turnstile } from "@repo/auth/turnstile";
import { Button, Input } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { login } from "./actions.ts";

export interface LoginFormProps {
  readonly csrf: string;
  readonly siteKey: string;
}

export function LoginForm({ csrf, siteKey }: LoginFormProps): ReactNode {
  const [state, action, pending] = useActionState(login, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <Input label="Email" name="email" type="email" autoComplete="username" required />
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="current-password"
        required
      />
      <Turnstile siteKey={siteKey} action="admin-login" resetKey={state.attempt} />
      <Button type="submit" loading={pending} fullWidth>
        Continue
      </Button>
    </form>
  );
}
