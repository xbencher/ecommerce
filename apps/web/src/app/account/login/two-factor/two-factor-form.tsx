"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, Input } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { completeTwoFactor } from "../../actions.ts";

export function TwoFactorForm({
  csrf,
  next,
}: {
  readonly csrf: string;
  readonly next: string;
}): ReactNode {
  const [state, action, pending] = useActionState(completeTwoFactor, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <input type="hidden" name="next" value={next} />
      <FormAlert state={state} />
      <Input
        label="6-digit code"
        name="code"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="\d{6}"
        maxLength={6}
        required
      />
      <Button type="submit" loading={pending} fullWidth>
        Verify
      </Button>
    </form>
  );
}
