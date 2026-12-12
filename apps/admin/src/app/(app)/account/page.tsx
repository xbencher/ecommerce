import { CSRF_FIELD, csrfToken } from "@repo/auth";
import { Badge, Button } from "@repo/ui";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { currentAdmin, type AdminSession } from "@/lib/current-admin";

import { revokeSession, signOut } from "../../session-actions.ts";

export const metadata: Metadata = { title: "Your account" };

const when = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

function describe(session: AdminSession): string {
  const seen = session.last_used_at ?? session.created_at;
  const device = session.user_agent ?? "Unknown device";
  return `${device} · ${session.ip_address ?? "unknown IP"} · last active ${when.format(new Date(seen))}`;
}

export default async function AccountPage(): Promise<ReactNode> {
  const { profile, sessions } = await currentAdmin();
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-16">
      <header className="flex flex-wrap items-end justify-between gap-6">
        <div className="flex flex-col gap-2">
          <p className="label-caps text-fg-muted">{env.BRAND_NAME} Admin</p>
          <h1 className="text-4xl">Welcome, {profile.full_name}</h1>
          <p className="text-fg-muted">{profile.email}</p>
        </div>
        <form action={signOut}>
          <input type="hidden" name={CSRF_FIELD} value={csrf} />
          <Button type="submit" variant="secondary">
            Sign out
          </Button>
        </form>
      </header>

      <section aria-labelledby="access-heading" className="flex flex-col gap-4">
        <h2 id="access-heading" className="text-2xl">
          Your access
        </h2>
        <p className="text-fg-muted">
          {profile.permissions.length} permissions from your roles. The sections above show what you
          can open.
        </p>
        <ul className="flex flex-wrap gap-2">
          {profile.permissions.map((permission) => (
            <li key={permission}>
              <Badge>{permission}</Badge>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="sessions-heading" className="flex flex-col gap-4">
        <h2 id="sessions-heading" className="text-2xl">
          Signed-in devices
        </h2>
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {sessions.map((session) => (
            <li key={session.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
              <span className="break-all">{describe(session)}</span>
              {session.current ? (
                <Badge tone="accent">This device</Badge>
              ) : (
                <form action={revokeSession}>
                  <input type="hidden" name={CSRF_FIELD} value={csrf} />
                  <input type="hidden" name="session_id" value={session.id} />
                  <Button type="submit" variant="ghost">
                    Sign out
                  </Button>
                </form>
              )}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
