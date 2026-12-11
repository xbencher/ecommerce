"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { verifyCode } from "../actions.ts";
import { CodeField } from "../code-field.tsx";

export function VerifyForm({ csrf }: { readonly csrf: string }): ReactNode {
  const [state, action, pending] = useActionState(verifyCode, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <CodeField />
      <Button type="submit" loading={pending} fullWidth>
        Verify and sign in
      </Button>
    </form>
  );
}
