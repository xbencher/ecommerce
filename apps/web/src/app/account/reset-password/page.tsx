import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { ResetForm } from "./reset-form.tsx";

export const metadata: Metadata = {
  title: "Choose a new password",
  robots: { index: false, follow: false },
  // The token travels in the URL fragment; never leak this page's address onwards.
  referrer: "no-referrer",
};

export default async function ResetPasswordPage(): Promise<ReactNode> {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Choose a new password</h1>
        <p className="text-fg-muted">
          You will be signed out everywhere, then you can sign in with the new password.
        </p>
      </header>
      <ResetForm csrf={await csrfToken(authConfig)} />
    </main>
  );
}
