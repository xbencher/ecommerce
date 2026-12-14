import type { Metadata } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";

import { FormSlot } from "./form-slot.tsx";
import { SubscribeForm } from "./subscribe-form.tsx";

export const metadata: Metadata = {
  title: "Newsletter",
  description: `New pieces, atelier news and private events from ${env.BRAND_NAME}, by email.`,
  alternates: { canonical: "/newsletter" },
};

export default function NewsletterPage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <h1 className="text-4xl">Newsletter</h1>
        <p className="text-fg-muted">
          New pieces, atelier news and invitations to private events — a few times a month. We send
          nothing until you confirm from the email we send you.
        </p>
      </header>
      <FormSlot render={(csrf) => <SubscribeForm csrf={csrf} siteKey={env.TURNSTILE_SITE_KEY} />} />
    </main>
  );
}
