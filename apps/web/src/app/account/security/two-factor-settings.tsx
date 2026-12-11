"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { QrSvg } from "@repo/auth/qr-svg";
import { Button, Input } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { beginTotpSetup, disableTotp, enableTotp, type TotpSetupState } from "../actions.ts";

const initialSetup: TotpSetupState = initialFormState;

const codeField = (
  <Input
    label="6-digit code"
    name="code"
    inputMode="numeric"
    autoComplete="one-time-code"
    pattern="\d{6}"
    maxLength={6}
    required
  />
);

function Disable({ csrf }: { readonly csrf: string }): ReactNode {
  const [state, action, pending] = useActionState(disableTotp, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <p className="text-fg-muted">On. Each sign-in asks for a code from your authenticator app.</p>
      <Input label="Password" name="password" type="password" autoComplete="current-password" />
      {codeField}
      <Button type="submit" variant="secondary" loading={pending}>
        Turn off
      </Button>
    </form>
  );
}

function Enable({
  csrf,
  setup,
}: {
  readonly csrf: string;
  readonly setup: TotpSetupState;
}): ReactNode {
  const [state, action, pending] = useActionState(enableTotp, initialFormState);
  if (setup.qr === undefined || setup.secret === undefined) return null;
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <QrSvg size={setup.qr.size} path={setup.qr.path} label="QR code for your authenticator app" />
      <p className="text-fg-muted">
        Scan the code with your authenticator app, or enter this key:{" "}
        <code className="break-all font-mono text-fg">{setup.secret}</code>
      </p>
      {codeField}
      <Button type="submit" loading={pending}>
        Turn on
      </Button>
    </form>
  );
}

export interface TwoFactorSettingsProps {
  readonly csrf: string;
  readonly enabled: boolean;
}

export function TwoFactorSettings({ csrf, enabled }: TwoFactorSettingsProps): ReactNode {
  const [setup, start, starting] = useActionState(beginTotpSetup, initialSetup);
  if (enabled) return <Disable csrf={csrf} />;
  if (setup.qr !== undefined) return <Enable csrf={csrf} setup={setup} />;
  return (
    <form action={start} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={setup} />
      <p className="text-fg-muted">
        Add a second step to sign-in with an authenticator app. Confirm your password to start.
      </p>
      <Input label="Password" name="password" type="password" autoComplete="current-password" />
      <Button type="submit" loading={starting}>
        Set up
      </Button>
    </form>
  );
}
