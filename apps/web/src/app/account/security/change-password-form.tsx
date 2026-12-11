"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, Input } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { changePassword } from "../actions.ts";

export function ChangePasswordForm({ csrf }: { readonly csrf: string }): ReactNode {
  const [state, action, pending] = useActionState(changePassword, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <Input
        label="Current password"
        name="current_password"
        type="password"
        autoComplete="current-password"
        required
      />
      <Input
        label="New password"
        name="new_password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={128}
        hint="At least 12 characters."
        required
      />
      <Button type="submit" loading={pending}>
        Change password
      </Button>
    </form>
  );
}
