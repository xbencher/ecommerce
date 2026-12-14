import { accessToken, csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { afterSignIn, onSite } from "@/lib/routes";

import { LoginForm } from "./login-form.tsx";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

export default async function LoginPage(props: PageProps<"/account/login">): Promise<ReactNode> {
  const { created, reset, next } = await props.searchParams;
  const destination = afterSignIn(Array.isArray(next) ? next[0] : next);
  if ((await accessToken(authConfig)) !== undefined) redirect(onSite(env.SITE_URL, destination));
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 pt-6 pb-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Sign in</h1>
      </header>
      <LoginForm
        csrf={await csrfToken(authConfig)}
        siteKey={env.TURNSTILE_SITE_KEY}
        notice={
          created === "1"
            ? "Your account is ready. We have emailed you a link to confirm your address."
            : reset === "1"
              ? "Your password is changed. Sign in with the new one."
              : undefined
        }
        next={destination}
      />
    </main>
  );
}
