"use client";

import { Button } from "@repo/ui";
import Link from "next/link";
import { useState, useSyncExternalStore, useTransition, type ReactNode } from "react";

import { verifyEmail } from "../actions.ts";
import {
  fragmentToken,
  notReadYet,
  subscribeToHash,
  type FragmentToken,
} from "@repo/auth/fragment";

type Outcome = "idle" | "done" | "failed";

/**
 * Confirms the address when the customer presses the button, not on page load: mail scanners
 * that open links must not be able to confirm an address on the customer's behalf.
 */
export function VerifyEmail({ csrf }: { readonly csrf: string }): ReactNode {
  const token: FragmentToken = useSyncExternalStore(subscribeToHash, fragmentToken, notReadYet);
  const [outcome, setOutcome] = useState<Outcome>("idle");
  const [pending, start] = useTransition();

  if (outcome === "done") {
    return (
      <p role="status">
        Thank you — your email is confirmed.{" "}
        <Link href="/account" className="underline underline-offset-4">
          Go to your account
        </Link>
      </p>
    );
  }
  if (token === null || outcome === "failed") {
    return (
      <p role="alert" className="text-fg-muted">
        This link has expired or was already used. Sign in and ask for a new one from your account
        page.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <p>Press the button to confirm this is your email address.</p>
      <Button
        loading={pending}
        disabled={token === undefined}
        onClick={() => {
          if (token === undefined) {
            return;
          }
          start(async () => {
            const result = await verifyEmail(csrf, token);
            setOutcome(result.ok ? "done" : "failed");
          });
        }}
      >
        Confirm my email
      </Button>
    </div>
  );
}
