"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { QrSvg } from "@repo/auth/qr-svg";
import { Button } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { beginEnrolment, completeEnrolment, type EnrolmentState } from "../actions.ts";
import { CodeField } from "../code-field.tsx";

const initialEnrolment: EnrolmentState = initialFormState;

export function EnrolForm({ csrf }: { readonly csrf: string }): ReactNode {
  const [setup, start, starting] = useActionState(beginEnrolment, initialEnrolment);
  const [state, confirm, confirming] = useActionState(completeEnrolment, initialFormState);

  if (setup.qr === undefined || setup.secret === undefined) {
    return (
      <form action={start} className="flex flex-col gap-6">
        <CsrfField token={csrf} />
        <FormAlert state={setup} />
        <Button type="submit" loading={starting} fullWidth>
          Show QR code
        </Button>
      </form>
    );
  }
  return (
    <form action={confirm} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <QrSvg size={setup.qr.size} path={setup.qr.path} label="QR code for your authenticator app" />
      <p className="text-fg-muted">
        Scan the code with your authenticator app, or enter this key:{" "}
        <code className="break-all font-mono text-fg">{setup.secret}</code>
      </p>
      <CodeField />
      <Button type="submit" loading={confirming} fullWidth>
        Confirm and sign in
      </Button>
    </form>
  );
}
