import { csrfToken } from "@repo/auth";
import { Badge, Button, Checkbox, Input, Select } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first } from "@/lib/operations";

import { createRedirect, deleteRedirect, updateRedirect } from "../actions.ts";

export const metadata: Metadata = { title: "Redirects" };

const STATUS_OPTIONS = [
  { value: "301", label: "301 Moved permanently" },
  { value: "308", label: "308 Permanent (keeps method)" },
  { value: "302", label: "302 Temporary" },
  { value: "307", label: "307 Temporary (keeps method)" },
];
const qSchema = z.string().trim().min(1).max(200).optional().catch(undefined);

function RedirectFields({ redirect }: { readonly redirect?: Schemas["RedirectRule"] }): ReactNode {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <Input
          label="From"
          name="from_path"
          maxLength={512}
          hint="e.g. /old-page"
          defaultValue={redirect?.from_path ?? ""}
          required
        />
        <Input
          label="To"
          name="to_path"
          maxLength={2048}
          hint="A site path or an https:// address."
          defaultValue={redirect?.to_path ?? ""}
          required
        />
        <Select
          label="Kind"
          name="status_code"
          options={STATUS_OPTIONS}
          defaultValue={String(redirect?.status_code ?? 301)}
        />
      </div>
      <Checkbox label="Active" name="is_active" defaultChecked={redirect?.is_active ?? true} />
    </>
  );
}

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function RedirectsPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("redirects:manage");
  const q = qSchema.parse(first((await searchParams)["q"]));
  const redirects = await must(
    (await adminApi()).GET("/admin/content/redirects", { params: { query: { q: q ?? null } } }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/content">← Content</Link>}
        title="Redirects"
        description="Each redirect goes straight to its final address: chains and loops are refused."
      />
      <search>
        <form method="get" className="flex flex-wrap items-end gap-4">
          <Input
            label="Search paths"
            name="q"
            type="search"
            maxLength={200}
            defaultValue={q ?? ""}
          />
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </search>
      <Section id="redirects" title="Redirects">
        {redirects.length === 0 ? (
          <EmptyState title="No redirects match" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {redirects.map((redirect) => (
              <li key={redirect.id} className="py-3">
                <details>
                  <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="break-all">{redirect.from_path}</span>
                    <span aria-hidden="true">→</span>
                    <span className="sr-only">to</span>
                    <span className="break-all">{redirect.to_path}</span>
                    <span className="text-sm text-fg-muted">
                      {redirect.status_code} · {redirect.hit_count} hit(s)
                    </span>
                    {redirect.is_active ? null : <Badge>Off</Badge>}
                  </summary>
                  <div className="flex flex-col gap-4 pt-4">
                    <ActionForm
                      action={updateRedirect.bind(null, redirect.id)}
                      csrf={csrf}
                      submitLabel="Save"
                    >
                      <input type="hidden" name="version" value={redirect.updated_at} />
                      <RedirectFields redirect={redirect} />
                    </ActionForm>
                    <ActionForm
                      action={deleteRedirect.bind(null, redirect.id)}
                      csrf={csrf}
                      submitLabel="Delete redirect"
                      variant="ghost"
                      confirm="Delete this redirect?"
                    />
                  </div>
                </details>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section id="new" title="Add a redirect">
        <ActionForm action={createRedirect} csrf={csrf} submitLabel="Add redirect" resetOnSuccess>
          <RedirectFields />
        </ActionForm>
      </Section>
    </main>
  );
}
