"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Turnstile } from "@repo/auth/turnstile";
import { Button, Input } from "@repo/ui";
import Link from "next/link";
import { useActionState, type ReactNode } from "react";

import { requestRecovery } from "../actions.ts";

export function RecoveryForm({
  csrf,
  siteKey,
}: {
  readonly csrf: string;
  readonly siteKey: string;
}): ReactNode {
  const [state, action, pending] = useActionState(requestRecovery, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <Input label="Email" name="email" type="email" autoComplete="email" required />
      <Turnstile siteKey={siteKey} action="customer-recovery" resetKey={state.attempt} />
      <Button type="submit" loading={pending} fullWidth>
        Email me a link
      </Button>
      <p className="text-fg-muted">
        Remembered it?{" "}
        <Link href="/account/login" className="text-fg underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </form>
  );
}
