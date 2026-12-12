"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, Input } from "@repo/ui";
import Link from "next/link";
import { useActionState, useSyncExternalStore, type ReactNode } from "react";

import { resetPassword } from "../actions.ts";
import {
  fragmentToken,
  notReadYet,
  subscribeToHash,
  type FragmentToken,
} from "../verify-email/fragment.ts";

/** The emailed link carries its token in the URL fragment, which only this browser sees. */
export function ResetForm({ csrf }: { readonly csrf: string }): ReactNode {
  const [state, action, pending] = useActionState(resetPassword, initialFormState);
  const token: FragmentToken = useSyncExternalStore(subscribeToHash, fragmentToken, notReadYet);
  if (token === null) {
    return (
      <p className="text-fg-muted">
        This page opens from the link we email you.{" "}
        <Link href="/account/forgot-password" className="text-fg underline underline-offset-4">
          Ask for a new link
        </Link>
        .
      </p>
    );
  }
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <input type="hidden" name="token" value={token ?? ""} />
      <FormAlert state={state} />
      <Input
        label="New password"
        name="new_password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={128}
        hint="At least 12 characters. A short phrase is easier to remember."
        required
      />
      <Button type="submit" loading={pending} disabled={token === undefined} fullWidth>
        Save new password
      </Button>
    </form>
  );
}
