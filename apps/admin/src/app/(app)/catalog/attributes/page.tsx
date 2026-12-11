import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input, Select } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { createAttribute } from "./actions.ts";
import { KIND_LABELS } from "./kinds.ts";

export const metadata: Metadata = { title: "Attributes" };

export default async function AttributesPage(): Promise<ReactNode> {
  const profile = await requirePermission("attributes:read");
  const manage = can(profile, "attributes:manage");
  const api = await adminApi();
  const [attributes, csrf] = await Promise.all([
    must(api.GET("/admin/catalog/attributes")),
    csrfToken(authConfig),
  ]);

  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title="Attributes"
        description="Reusable product properties: colour, size, material, origin… Link them to categories to use them."
      />

      <Section id="list" title="All attributes">
        {attributes.length === 0 ? (
          <EmptyState title="No attributes yet">
            <p className="text-fg-muted">
              {manage ? "Create the first one below." : "Ask a catalog manager to add one."}
            </p>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Name
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Code
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Kind
                  </th>
                  <th scope="col" className="py-3 font-normal">
                    Values
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {attributes.map((attribute) => (
                  <tr key={attribute.id}>
                    <td className="py-3 pr-6">
                      <Link href={`/catalog/attributes/${attribute.id}`}>{attribute.name}</Link>{" "}
                      {attribute.is_variant_axis ? (
                        <Badge tone="accent">Variant option</Badge>
                      ) : null}
                    </td>
                    <td className="py-3 pr-6 font-mono text-sm">{attribute.code}</td>
                    <td className="py-3 pr-6">{KIND_LABELS[attribute.kind] ?? attribute.kind}</td>
                    <td className="py-3">{attribute.values.length || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {manage ? (
        <Section
          id="new"
          title="New attribute"
          description="The code and kind cannot change later: products are stored against them."
        >
          <ActionForm action={createAttribute} csrf={csrf} submitLabel="Create attribute">
            <div className="grid gap-5 md:grid-cols-2">
              <Input label="Name" name="name" required maxLength={80} />
              <Input
                label="Code"
                name="code"
                required
                maxLength={64}
                pattern="[a-z][a-z0-9_]*"
                hint="Lowercase, e.g. colour or strap_length."
              />
              <Select
                label="Kind"
                name="kind"
                options={Object.entries(KIND_LABELS).map(([value, text]) => ({
                  value,
                  label: text,
                }))}
                defaultValue="select"
              />
              <Input label="Unit" name="unit" maxLength={16} hint="Optional, e.g. cm or g." />
              <Checkbox
                label="Variant option"
                name="is_variant_axis"
                hint="Each value makes a separately stocked variant (single choice or colour only)."
              />
              <Checkbox label="Filterable on the storefront" name="is_filterable" />
            </div>
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
