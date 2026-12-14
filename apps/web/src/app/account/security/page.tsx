import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { currentCustomer } from "../current-customer.ts";
import { ChangePasswordForm } from "./change-password-form.tsx";
import { TwoFactorSettings } from "./two-factor-settings.tsx";

export const metadata: Metadata = { title: "Password & security", robots: { index: false } };

export default async function SecurityPage(): Promise<ReactNode> {
  const customer = await currentCustomer("/account/security");
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex max-w-2xl flex-col gap-12 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <Link href="/account" className="label-caps text-fg-muted">
          ← Your account
        </Link>
        <h1 className="text-4xl">Password &amp; security</h1>
      </header>
      <section aria-labelledby="password-heading" className="flex flex-col gap-6">
        <h2 id="password-heading" className="text-2xl">
          Change password
        </h2>
        <ChangePasswordForm csrf={csrf} />
      </section>
      <section aria-labelledby="totp-heading" className="flex flex-col gap-6">
        <h2 id="totp-heading" className="text-2xl">
          Two-step verification
        </h2>
        <TwoFactorSettings csrf={csrf} enabled={customer.totp_enabled} />
      </section>
    </main>
  );
}
