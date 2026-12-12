"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Turnstile } from "@repo/auth/turnstile";
import { Button, Input } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { subscribe } from "./actions.ts";

export function SubscribeForm({
  csrf,
  siteKey,
}: {
  readonly csrf: string;
  readonly siteKey: string;
}): ReactNode {
  const [state, action, pending] = useActionState(subscribe, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-6" noValidate>
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      <Input label="Email" name="email" type="email" autoComplete="email" required />
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" name="consent" value="yes" required className="mt-1 size-4" />
        <span>
          Yes, email me about new pieces, atelier news and private events. I can unsubscribe at any
          time from any email.
        </span>
      </label>
      <Turnstile siteKey={siteKey} action="newsletter" resetKey={state.attempt} />
      <Button type="submit" loading={pending} fullWidth>
        Subscribe
      </Button>
    </form>
  );
}
