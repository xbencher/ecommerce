import { csrfToken } from "@repo/auth";
import { Badge, Input, Select } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

import { recordMovement, setThreshold } from "../actions.ts";

export const metadata: Metadata = { title: "Stock item" };

const REASONS: Record<string, string> = {
  receipt: "Received",
  adjustment: "Counted adjustment",
  damage: "Damaged",
  reservation: "Held for an order",
  release: "Hold released",
  sale: "Sold",
  return: "Returned",
  production: "Used in production",
};

export default async function InventoryItemPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  const profile = await requirePermission("inventory:read");
  const { id } = await params;
  const { item, movements } = await must(
    (await adminApi()).GET("/admin/inventory/{item_id}", { params: { path: { item_id: id } } }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={
          <Link href="/inventory" className="text-fg-muted">
            ← Inventory
          </Link>
        }
        title={item.name}
        description={`${item.code}${item.detail === null ? "" : ` · ${item.detail}`}`}
        actions={item.low ? <Badge tone="sale">Low stock</Badge> : null}
      />
      <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
        {[
          ["On hand", `${String(item.on_hand)} ${item.unit}`],
          ["Held for orders", String(item.reserved)],
          ["Available", String(item.available)],
          ["Low-stock level", String(item.low_stock_threshold)],
        ].map(([label, value]) => (
          <div key={label} className="flex flex-col gap-1">
            <dt className="label-caps text-fg-muted">{label}</dt>
            <dd className="text-2xl tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="grid gap-10 md:grid-cols-2">
        {can(profile, "inventory:adjust") ? (
          <Section id="record" title="Record a change">
            <ActionForm action={recordMovement} csrf={csrf} submitLabel="Record" resetOnSuccess>
              <input type="hidden" name="item_id" value={item.id} />
              <Select
                label="What happened"
                name="reason"
                options={[
                  { value: "receipt", label: "Received stock" },
                  { value: "adjustment", label: "Counted: correct the level" },
                  { value: "damage", label: "Damaged or lost" },
                ]}
                required
              />
              <Input
                label={`Quantity (${item.unit})`}
                name="delta"
                inputMode="numeric"
                hint="Negative to take stock away (counts and damage)."
                required
              />
              <Input label="Note" name="note" minLength={3} maxLength={500} required />
            </ActionForm>
          </Section>
        ) : null}
        {can(profile, "inventory:configure") ? (
          <Section
            id="threshold"
            title="Low-stock level"
            description="Staff with stock permissions are emailed once when available stock falls to this level."
          >
            <ActionForm action={setThreshold} csrf={csrf} submitLabel="Save level">
              <input type="hidden" name="item_id" value={item.id} />
              <Input
                label="Alert at or below"
                name="low_stock_threshold"
                inputMode="numeric"
                defaultValue={String(item.low_stock_threshold)}
                required
              />
            </ActionForm>
          </Section>
        ) : null}
      </div>
      <Section id="movements" title="Recent movements" description="The last 100, newest first.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[40rem] text-left">
            <thead className="label-caps text-fg-muted">
              <tr className="border-b border-border">
                <th scope="col" className="py-3 pr-6 font-normal">
                  When
                </th>
                <th scope="col" className="py-3 pr-6 font-normal">
                  What
                </th>
                <th scope="col" className="py-3 pr-6 text-right font-normal">
                  Change
                </th>
                <th scope="col" className="py-3 font-normal">
                  By
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {movements.map((movement) => (
                <tr key={movement.id}>
                  <td className="py-3 pr-6 text-sm">{when(movement.created_at)}</td>
                  <td className="py-3 pr-6">
                    {REASONS[movement.reason] ?? movement.reason}
                    {movement.note === null ? null : (
                      <span className="block text-sm text-fg-muted">{movement.note}</span>
                    )}
                  </td>
                  <td className="py-3 pr-6 text-right tabular-nums">
                    {movement.delta > 0 ? `+${String(movement.delta)}` : movement.delta}
                  </td>
                  <td className="py-3 text-sm">{movement.actor_name ?? "System"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </main>
  );
}
