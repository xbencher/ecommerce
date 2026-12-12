import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

import { inviteStaff } from "./actions.ts";
import { STATUS } from "./status.ts";

export const metadata: Metadata = { title: "Staff" };

export default async function StaffPage(): Promise<ReactNode> {
  const profile = await requirePermission("admin_users:read");
  const api = await adminApi();
  const [staff, roles] = await Promise.all([
    must(api.GET("/admin/staff")),
    api.GET("/admin/roles").then((r) => r.data ?? []),
  ]);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Staff"
        description="Everyone signs in with a password and an authenticator app."
        actions={
          can(profile, "roles:manage") ? (
            <Link href="/staff/roles">Roles and permissions</Link>
          ) : null
        }
      />
      <Section id="staff" title="Admin users">
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {staff.map((member) => (
            <li key={member.id} className="flex flex-wrap items-center justify-between gap-4 py-3">
              <span className="flex flex-col">
                <Link href={`/staff/${member.id}`}>{member.full_name}</Link>
                <span className="text-sm break-all text-fg-muted">
                  {member.email} · {member.roles.map((r) => r.name).join(", ")}
                  {member.last_login_at === null ? "" : ` · last in ${when(member.last_login_at)}`}
                </span>
              </span>
              <Badge tone={member.status === "active" ? "accent" : "neutral"}>
                {STATUS[member.status]}
              </Badge>
            </li>
          ))}
        </ul>
      </Section>
      {can(profile, "admin_users:manage") ? (
        <Section
          id="invite"
          title="Invite someone"
          description="They get an email link, valid for 72 hours, to choose a password and connect an authenticator app."
        >
          <ActionForm
            action={inviteStaff}
            csrf={await csrfToken(authConfig)}
            submitLabel="Send invitation"
          >
            <div className="grid gap-4 md:grid-cols-2">
              <Input label="Full name" name="full_name" maxLength={120} required />
              <Input label="Email" name="email" type="email" maxLength={254} required />
            </div>
            <fieldset className="flex flex-col gap-2">
              <legend className="label-caps text-fg-muted">Roles</legend>
              {roles.map((role) => (
                <Checkbox
                  key={role.id}
                  label={`${role.name}: ${role.description}`}
                  name="role_ids"
                  value={role.id}
                />
              ))}
            </fieldset>
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
