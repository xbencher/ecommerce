import { accessToken, csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { AuthShell } from "./auth-shell.tsx";
import { LoginForm } from "./login-form.tsx";

export const metadata: Metadata = { title: "Sign in" };

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function LoginPage({ searchParams }: Props): Promise<ReactNode> {
  if ((await accessToken(authConfig)) !== undefined) redirect("/");
  const invited = (await searchParams)["invited"] === "1";
  return (
    <AuthShell
      eyebrow="Staff sign-in"
      title="Sign in"
      {...(invited
        ? { intro: "Your account is ready. Sign in with your new password and code." }
        : {})}
    >
      <LoginForm csrf={await csrfToken(authConfig)} siteKey={env.TURNSTILE_SITE_KEY} />
    </AuthShell>
  );
}
