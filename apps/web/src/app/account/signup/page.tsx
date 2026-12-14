import { accessToken, csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { SignupForm } from "./signup-form.tsx";

export const metadata: Metadata = { title: "Create an account", robots: { index: false } };

export default async function SignupPage(): Promise<ReactNode> {
  if ((await accessToken(authConfig)) !== undefined) redirect("/account");
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Create an account</h1>
      </header>
      <SignupForm csrf={await csrfToken(authConfig)} siteKey={env.TURNSTILE_SITE_KEY} />
    </main>
  );
}
