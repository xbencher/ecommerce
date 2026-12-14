import type { Metadata } from "next";
import type { ReactNode } from "react";

import { FormSlot } from "../form-slot.tsx";
import { LinkStep } from "../link-step.tsx";

export const metadata: Metadata = {
  title: "Confirm your subscription",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function NewsletterStepPage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Newsletter</p>
        <h1 className="text-4xl">Confirm your subscription</h1>
      </header>
      <FormSlot render={(csrf) => <LinkStep csrf={csrf} step="confirm" />} />
    </main>
  );
}
