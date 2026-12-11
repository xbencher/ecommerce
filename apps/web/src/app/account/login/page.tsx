import { accessToken, csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { LoginForm } from "./login-form.tsx";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

export default async function LoginPage(props: PageProps<"/account/login">): Promise<ReactNode> {
  if ((await accessToken(authConfig)) !== undefined) redirect("/account");
  const { created } = await props.searchParams;
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Sign in</h1>
      </header>
      <LoginForm
        csrf={await csrfToken(authConfig)}
        siteKey={env.TURNSTILE_SITE_KEY}
        notice={created === "1" ? "Your account is ready. Sign in to continue." : undefined}
      />
    </main>
  );
}
