import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { AuthShell } from "../login/auth-shell.tsx";
import { InviteForm } from "./invite-form.tsx";

export const metadata: Metadata = { title: "Accept your invitation" };

export default async function AcceptInvitePage(): Promise<ReactNode> {
  return (
    <AuthShell
      eyebrow="Invitation"
      title="Set up your admin account"
      intro="Choose a password and connect an authenticator app. You will need both every time you sign in."
    >
      <InviteForm csrf={await csrfToken(authConfig)} />
    </AuthShell>
  );
}
