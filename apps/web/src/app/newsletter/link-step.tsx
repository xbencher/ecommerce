"use client";

import {
  fragmentReader,
  notReadYet,
  subscribeToHash,
  type FragmentToken,
} from "@repo/auth/fragment";
import { Button } from "@repo/ui";
import { useState, useSyncExternalStore, useTransition, type ReactNode } from "react";

import { confirmSubscription, unsubscribe } from "./actions.ts";
import { SIGNED_LINK } from "./link-token.ts";

const readToken = fragmentReader(SIGNED_LINK);

type StepName = "confirm" | "unsubscribe";

interface Step {
  readonly run: (csrf: string, token: string) => Promise<{ readonly ok: boolean }>;
  readonly prompt: string;
  readonly button: string;
  readonly done: string;
  readonly failed: string;
}

const STEPS: Readonly<Record<StepName, Step>> = {
  confirm: {
    run: confirmSubscription,
    prompt: "Press the button to confirm you would like our emails.",
    button: "Confirm my subscription",
    done: "Thank you — you are subscribed. Every email has a link to unsubscribe.",
    failed:
      "This link has expired or no longer applies. You can subscribe again from the newsletter page.",
  },
  unsubscribe: {
    run: unsubscribe,
    prompt: "Press the button to stop our marketing emails to this address.",
    button: "Unsubscribe",
    done: "You are unsubscribed and will receive no more newsletters. Order emails still arrive.",
    failed: "This link is not valid. Please use the unsubscribe link from a recent email.",
  },
};

/**
 * Acts only when the visitor presses the button: mail scanners that open links must not be
 * able to subscribe or unsubscribe anyone. The token stays in the fragment, never in logs.
 */
export function LinkStep({
  csrf,
  step,
}: {
  readonly csrf: string;
  readonly step: StepName;
}): ReactNode {
  const copy = STEPS[step];
  const token: FragmentToken = useSyncExternalStore(subscribeToHash, readToken, notReadYet);
  const [outcome, setOutcome] = useState<"idle" | "done" | "failed">("idle");
  const [pending, start] = useTransition();
  if (outcome === "done") return <p role="status">{copy.done}</p>;
  if (token === null || outcome === "failed") {
    return (
      <p role="alert" className="text-fg-muted">
        {copy.failed}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <p>{copy.prompt}</p>
      <Button
        loading={pending}
        disabled={token === undefined}
        onClick={() => {
          if (token === undefined) return;
          start(async () => {
            const result = await copy.run(csrf, token);
            setOutcome(result.ok ? "done" : "failed");
          });
        }}
      >
        {copy.button}
      </Button>
    </div>
  );
}
