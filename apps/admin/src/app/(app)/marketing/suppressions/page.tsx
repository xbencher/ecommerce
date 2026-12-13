import { csrfToken } from "@repo/auth";
import { Badge, Button, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first, when } from "@/lib/operations";

import { addSuppression, removeSuppression } from "../campaigns/actions.ts";
import { SUPPRESSION_REASON } from "../campaigns/describe.ts";

export const metadata: Metadata = { title: "Suppressed addresses" };

const query = z.string().trim().min(1).max(254).optional().catch(undefined);

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function SuppressionsPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("newsletter:manage");
  const q = query.parse(first((await searchParams)["q"]));
  const entries = await must(
    (await adminApi()).GET("/admin/marketing/suppressions", {
      params: { query: { q: q ?? null } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/campaigns">← Campaigns</Link>}
        title="Suppressed addresses"
        description="No newsletter goes to these addresses, whatever their subscription. Hard bounces are added automatically. Order and account emails still go."
      />
      <search>
        <form
          method="get"
          action="/marketing/suppressions"
          className="grid items-end gap-4 md:grid-cols-[1fr_auto]"
        >
          <Input label="Email" name="q" type="search" maxLength={254} defaultValue={q ?? ""} />
          <Button type="submit" variant="secondary">
            Find
          </Button>
        </form>
      </search>
      <Section id="list" title="Addresses">
        {entries.length === 0 ? (
          <EmptyState title={q === undefined ? "No suppressed addresses" : "Nothing matches"} />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {entries.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-center justify-between gap-4 py-3">
                <span className="flex flex-col">
                  <span className="break-all">{entry.email}</span>
                  <span className="text-sm text-fg-muted">
                    {when(entry.created_at)}
                    {entry.detail === "" ? "" : ` · ${entry.detail}`}
                  </span>
                </span>
                <span className="flex items-center gap-4">
                  <Badge>{SUPPRESSION_REASON[entry.reason]}</Badge>
                  <ActionForm
                    action={removeSuppression}
                    csrf={csrf}
                    submitLabel="Remove"
                    variant="ghost"
                    confirm={`Allow newsletters to ${entry.email} again?`}
                  >
                    <input type="hidden" name="suppression_id" value={entry.id} />
                  </ActionForm>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section
        id="add"
        title="Add an address"
        description="For a complaint passed on to you, or someone who asked not to be emailed."
      >
        <ActionForm action={addSuppression} csrf={csrf} submitLabel="Add" resetOnSuccess>
          <Input label="Email" name="email" type="email" maxLength={254} required />
          <Input label="Note (optional)" name="detail" maxLength={200} />
        </ActionForm>
      </Section>
    </main>
  );
}
