import { csrfToken, pendingLogin } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { AuthShell } from "../auth-shell.tsx";
import { VerifyForm } from "./verify-form.tsx";

export const metadata: Metadata = { title: "Verify" };

export default async function TwoFactorPage(): Promise<ReactNode> {
  if ((await pendingLogin(authConfig)) === undefined) redirect("/login");
  return (
    <AuthShell
      eyebrow="Two-step verification"
      title="Enter your code"
      intro="Open your authenticator app and enter the 6-digit code."
    >
      <VerifyForm csrf={await csrfToken(authConfig)} />
    </AuthShell>
  );
}
