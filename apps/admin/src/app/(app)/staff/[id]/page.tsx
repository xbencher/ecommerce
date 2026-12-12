import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

import {
  resendInvitation,
  resetStaffAccess,
  revokeAllStaffSessions,
  revokeStaffSession,
  setStaffActive,
  updateStaff,
} from "../actions.ts";
import { STATUS } from "../status.ts";

export const metadata: Metadata = { title: "Admin user" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function StaffMemberPage({ params }: Props): Promise<ReactNode> {
  const profile = await requirePermission("admin_users:read");
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const api = await adminApi();
  const [member, roles] = await Promise.all([
    must(api.GET("/admin/staff/{user_id}", { params: { path: { user_id: id } } })),
    api.GET("/admin/roles").then((r) => r.data ?? []),
  ]);
  const csrf = await csrfToken(authConfig);
  const manage = can(profile, "admin_users:manage") && member.id !== profile.id;
  const held = new Set(member.roles.map((r) => r.id));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/staff">← Staff</Link>}
        title={member.full_name}
        description={`${member.email} · added ${when(member.created_at)}`}
      />
      <p className="flex flex-wrap gap-2">
        <Badge tone={member.status === "active" ? "accent" : "neutral"}>
          {STATUS[member.status]}
        </Badge>
        <Badge>{member.totp_enabled ? "Authenticator connected" : "No authenticator yet"}</Badge>
      </p>
      {member.id === profile.id ? (
        <p className="text-fg-muted">
          This is you. Ask another administrator to change your access; your own devices are under{" "}
          <Link href="/account">Account</Link>.
        </p>
      ) : null}

      <Section id="access" title="Name and roles">
        {manage ? (
          <ActionForm action={updateStaff.bind(null, member.id)} csrf={csrf} submitLabel="Save">
            <Input
              label="Full name"
              name="full_name"
              maxLength={120}
              defaultValue={member.full_name}
              required
            />
            <fieldset className="flex flex-col gap-2">
              <legend className="label-caps text-fg-muted">Roles</legend>
              {roles.map((role) => (
                <Checkbox
                  key={role.id}
                  label={`${role.name}: ${role.description}`}
                  name="role_ids"
                  value={role.id}
                  defaultChecked={held.has(role.id)}
                />
              ))}
            </fieldset>
          </ActionForm>
        ) : (
          <p>{member.roles.map((r) => r.name).join(", ")}</p>
        )}
      </Section>

      {can(profile, "sessions:manage") ? (
        <Section id="sessions" title="Signed-in devices">
          {member.sessions.length === 0 ? (
            <EmptyState title="Not signed in anywhere" />
          ) : (
            <>
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {member.sessions.map((session) => (
                  <li
                    key={session.id}
                    className="flex flex-wrap items-center justify-between gap-4 py-3"
                  >
                    <span className="break-all">
                      {session.user_agent ?? "Unknown device"} ·{" "}
                      {session.ip_address ?? "unknown IP"} · last active{" "}
                      {when(session.last_used_at ?? session.created_at)}
                    </span>
                    <ActionForm
                      action={revokeStaffSession.bind(null, member.id, session.id)}
                      csrf={csrf}
                      submitLabel="Sign out"
                      variant="ghost"
                    />
                  </li>
                ))}
              </ul>
              <ActionForm
                action={revokeAllStaffSessions.bind(null, member.id)}
                csrf={csrf}
                submitLabel="Sign out everywhere"
                variant="secondary"
              />
            </>
          )}
        </Section>
      ) : null}

      {manage ? (
        <Section id="account" title="Account">
          {member.status === "invited" ? (
            <ActionForm
              action={resendInvitation.bind(null, member.id)}
              csrf={csrf}
              submitLabel="Send the invitation again"
              variant="secondary"
            />
          ) : (
            <ActionForm
              action={resetStaffAccess.bind(null, member.id)}
              csrf={csrf}
              submitLabel="Reset password and authenticator"
              variant="secondary"
              confirm="Sign them out, clear their password and authenticator, and email a new invitation?"
            />
          )}
          <ActionForm
            action={setStaffActive.bind(null, member.id)}
            csrf={csrf}
            submitLabel={member.status === "deactivated" ? "Reactivate" : "Deactivate"}
            variant="secondary"
            {...(member.status === "deactivated"
              ? {}
              : { confirm: `Deactivate ${member.full_name} and sign them out everywhere?` })}
          >
            {member.status === "deactivated" ? (
              <input type="hidden" name="active" value="on" />
            ) : null}
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
