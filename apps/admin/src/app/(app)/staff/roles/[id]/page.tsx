import { csrfToken } from "@repo/auth";
import { Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { deleteRole, updateRole } from "../../actions.ts";
import { PermissionMatrix } from "../../permission-matrix.tsx";

export const metadata: Metadata = { title: "Role" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function RolePage({ params }: Props): Promise<ReactNode> {
  const profile = await requirePermission("roles:manage");
  const { id } = await params;
  const api = await adminApi();
  const [roles, catalog] = await Promise.all([
    must(api.GET("/admin/roles")),
    must(api.GET("/admin/permissions")),
  ]);
  const role = roles.find((r) => r.id === id);
  if (role === undefined) notFound();
  const csrf = await csrfToken(authConfig);
  // The Super Admin role always holds every permission; only its name can change.
  const fixed = role.key === "super_admin";
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/staff/roles">← Roles</Link>}
        title={role.name}
        description={`${role.key} · ${String(role.member_count)} member(s)`}
      />
      <Section id="permissions" title="Permissions">
        <ActionForm action={updateRole.bind(null, role.id)} csrf={csrf} submitLabel="Save role">
          {role.permissions.map((key) => (
            <input key={key} type="hidden" name="loaded_permissions" value={key} />
          ))}
          <Input label="Name" name="name" maxLength={80} defaultValue={role.name} required />
          <Textarea
            label="Description"
            name="description"
            rows={2}
            maxLength={500}
            defaultValue={role.description}
          />
          <PermissionMatrix
            catalog={catalog.permissions}
            granted={new Set(role.permissions)}
            grantable={new Set(profile.permissions)}
            disabled={fixed}
          />
        </ActionForm>
      </Section>
      {role.is_system ? null : (
        <Section id="delete" title="Delete" description="Only a role nobody holds can be deleted.">
          <ActionForm
            action={deleteRole.bind(null, role.id)}
            csrf={csrf}
            submitLabel="Delete role"
            variant="secondary"
            confirm={`Delete the ${role.name} role?`}
          />
        </Section>
      )}
    </main>
  );
}
