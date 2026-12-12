"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import {
  fragmentToken,
  notReadYet,
  subscribeToHash,
  type FragmentToken,
} from "@repo/auth/fragment";
import { QrSvg } from "@repo/auth/qr-svg";
import { Button, Input } from "@repo/ui";
import { useActionState, useSyncExternalStore, type ReactNode } from "react";

import { CodeField } from "../login/code-field.tsx";
import { acceptInvitation, startInvitation, type InvitationState } from "./actions.ts";

const initialInvitation: InvitationState = initialFormState;

/** The emailed link carries its token in the URL fragment, which only this browser sees. */
export function InviteForm({ csrf }: { readonly csrf: string }): ReactNode {
  const token: FragmentToken = useSyncExternalStore(subscribeToHash, fragmentToken, notReadYet);
  const [setup, start, starting] = useActionState(startInvitation, initialInvitation);
  const [state, accept, accepting] = useActionState(acceptInvitation, initialFormState);

  if (token === null) {
    return (
      <p role="alert">
        This link is incomplete. Open the invitation from your email again, or ask an administrator
        to resend it.
      </p>
    );
  }
  if (setup.qr === undefined || setup.secret === undefined) {
    return (
      <form action={start} className="flex flex-col gap-6">
        <CsrfField token={csrf} />
        <input type="hidden" name="token" value={token ?? ""} />
        <FormAlert state={setup} />
        <Button type="submit" loading={starting} disabled={token === undefined} fullWidth>
          Begin setup
        </Button>
      </form>
    );
  }
  return (
    <form action={accept} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <input type="hidden" name="token" value={token ?? ""} />
      <FormAlert state={state} />
      <p>
        Welcome, {setup.name}. You will sign in as <strong>{setup.email}</strong>.
      </p>
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        hint="At least 12 characters. A short sentence is easy to remember and hard to guess."
        required
      />
      <Input
        label="Repeat password"
        name="confirm"
        type="password"
        autoComplete="new-password"
        required
      />
      <QrSvg size={setup.qr.size} path={setup.qr.path} label="QR code for your authenticator app" />
      <p className="text-fg-muted">
        Scan the code with your authenticator app, or enter this key:{" "}
        <code className="break-all font-mono text-fg">{setup.secret}</code>
      </p>
      <CodeField />
      <Button type="submit" loading={accepting} fullWidth>
        Finish setup
      </Button>
    </form>
  );
}
