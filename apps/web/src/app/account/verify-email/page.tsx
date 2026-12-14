import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { VerifyEmail } from "./verify-email.tsx";

export const metadata: Metadata = {
  title: "Confirm your email",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function VerifyEmailPage(): Promise<ReactNode> {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Confirm your email</h1>
      </header>
      <VerifyEmail csrf={await csrfToken(authConfig)} />
    </main>
  );
}
