import { csrfToken, pendingLogin } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { AuthShell } from "../auth-shell.tsx";
import { EnrolForm } from "./enrol-form.tsx";

export const metadata: Metadata = { title: "Set up two-step verification" };

export default async function SetupTwoFactorPage(): Promise<ReactNode> {
  if ((await pendingLogin(authConfig)) === undefined) redirect("/login");
  return (
    <AuthShell
      eyebrow="Two-step verification"
      title="Secure your account"
      intro="Admin accounts require an authenticator app. You will need it every time you sign in."
    >
      <EnrolForm csrf={await csrfToken(authConfig)} />
    </AuthShell>
  );
}
