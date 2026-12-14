import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { RecoveryForm } from "./recovery-form.tsx";

export const metadata: Metadata = { title: "Forgotten password", robots: { index: false } };

export default async function ForgotPasswordPage(): Promise<ReactNode> {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Forgotten password</h1>
        <p className="text-fg-muted">
          Enter the email you use with us and we will send you a link to choose a new password.
        </p>
      </header>
      <RecoveryForm csrf={await csrfToken(authConfig)} siteKey={env.TURNSTILE_SITE_KEY} />
    </main>
  );
}
