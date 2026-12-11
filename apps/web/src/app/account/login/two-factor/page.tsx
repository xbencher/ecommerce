import { csrfToken, pendingLogin } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { TwoFactorForm } from "./two-factor-form.tsx";

export const metadata: Metadata = { title: "Two-step verification", robots: { index: false } };

export default async function TwoFactorPage(): Promise<ReactNode> {
  if ((await pendingLogin(authConfig)) === undefined) redirect("/account/login");
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Two-step verification</p>
        <h1 className="text-4xl">Enter your code</h1>
        <p className="text-fg-muted">Open your authenticator app and enter the 6-digit code.</p>
      </header>
      <TwoFactorForm csrf={await csrfToken(authConfig)} />
    </main>
  );
}
