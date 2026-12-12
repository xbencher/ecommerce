import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { createRole } from "../actions.ts";
import { PermissionMatrix } from "../permission-matrix.tsx";

export const metadata: Metadata = { title: "Roles" };

export default async function RolesPage(): Promise<ReactNode> {
  const profile = await requirePermission("roles:manage");
  const api = await adminApi();
  const [roles, catalog] = await Promise.all([
    must(api.GET("/admin/roles")),
    must(api.GET("/admin/permissions")),
  ]);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/staff">← Staff</Link>}
        title="Roles and permissions"
        description="Changes take effect within a minute for everyone holding the role."
      />
      <Section id="roles" title="Roles">
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {roles.map((role) => (
            <li key={role.id} className="flex flex-wrap items-center justify-between gap-4 py-3">
              <span className="flex flex-col">
                <Link href={`/staff/roles/${role.id}`}>{role.name}</Link>
                <span className="text-sm text-fg-muted">
                  {role.permissions.length} permission(s) · {role.member_count} member(s)
                </span>
              </span>
              {role.is_system ? <Badge>Built in</Badge> : null}
            </li>
          ))}
        </ul>
      </Section>
      <Section id="new" title="New role">
        <ActionForm
          action={createRole}
          csrf={await csrfToken(authConfig)}
          submitLabel="Create role"
        >
          <div className="grid gap-4 md:grid-cols-2">
            <Input label="Name" name="name" maxLength={80} required />
            <Input
              label="Key"
              name="key"
              maxLength={64}
              hint="Lowercase and underscores, e.g. studio_lead. Cannot change later."
              required
            />
          </div>
          <Textarea label="Description" name="description" rows={2} maxLength={500} />
          <PermissionMatrix
            catalog={catalog.permissions}
            granted={new Set()}
            grantable={new Set(profile.permissions)}
          />
        </ActionForm>
      </Section>
    </main>
  );
}
