"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { resendVerification } from "./actions.ts";

export function ResendVerification({ csrf }: { readonly csrf: string }): ReactNode {
  const [state, action, pending] = useActionState(resendVerification, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-3 border-l-2 border-current pl-4">
      <CsrfField token={csrf} />
      <p>Please confirm your email address with the link we sent you.</p>
      <FormAlert state={state} />
      <div>
        <Button type="submit" variant="secondary" loading={pending}>
          Send a new link
        </Button>
      </div>
    </form>
  );
}
