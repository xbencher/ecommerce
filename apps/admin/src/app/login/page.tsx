import { accessToken, csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { AuthShell } from "./auth-shell.tsx";
import { LoginForm } from "./login-form.tsx";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage(): Promise<ReactNode> {
  if ((await accessToken(authConfig)) !== undefined) redirect("/");
  return (
    <AuthShell eyebrow="Staff sign-in" title="Sign in">
      <LoginForm csrf={await csrfToken(authConfig)} siteKey={env.TURNSTILE_SITE_KEY} />
    </AuthShell>
  );
}
