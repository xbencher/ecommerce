import { Button, Input } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { first, when } from "@/lib/operations";

import { readFilters } from "./filters.ts";

export const metadata: Metadata = { title: "Audit log" };

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

function json(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

export default async function AuditPage({ searchParams }: Props): Promise<ReactNode> {
  const profile = await requirePermission("audit_log:read");
  const raw = await searchParams;
  const filters = readFilters(raw);
  const cursor = first(raw["cursor"]);
  const page = await must(
    (await adminApi()).GET("/admin/audit", {
      params: { query: { ...filters.query, cursor: cursor ?? null } },
    }),
  );
  const shown = new URLSearchParams(filters.shown);
  function nextLink(next: string): Route {
    const query = new URLSearchParams(shown);
    query.set("cursor", next);
    return `/audit?${query.toString()}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Audit log"
        description="Every change in the admin, and sign-ins, newest first. Entries cannot be edited or deleted."
        actions={
          can(profile, "audit_log:export") ? (
            <a href={`/audit/export?${shown.toString()}`} download>
              Export CSV
            </a>
          ) : null
        }
      />
      <search>
        <form method="get" className="grid items-end gap-4 md:grid-cols-3">
          <Input
            label="Action"
            name="action"
            maxLength={100}
            hint="Exact, or a prefix ending in a dot: catalog."
            defaultValue={filters.shown["action"] ?? ""}
          />
          <Input
            label="Entity type"
            name="entity_type"
            maxLength={64}
            hint="e.g. product, order"
            defaultValue={filters.shown["entity_type"] ?? ""}
          />
          <Input
            label="Entity id"
            name="entity_id"
            maxLength={64}
            defaultValue={filters.shown["entity_id"] ?? ""}
          />
          <Input
            label="From (India time)"
            name="since"
            type="datetime-local"
            defaultValue={filters.shown["since"] ?? ""}
          />
          <Input
            label="To (India time)"
            name="until"
            type="datetime-local"
            defaultValue={filters.shown["until"] ?? ""}
          />
          <div className="flex gap-4">
            <Button type="submit" variant="secondary">
              Filter
            </Button>
            <Link href="/audit" className="self-center">
              Clear
            </Link>
          </div>
        </form>
      </search>
      <Section id="entries" title="Entries">
        {page.entries.length === 0 ? (
          <EmptyState title="Nothing matches" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {page.entries.map((entry) => (
              <li key={entry.id} className="py-3">
                <details>
                  <summary className="flex cursor-pointer flex-wrap gap-x-3 gap-y-1">
                    <span className="font-mono">{entry.action}</span>
                    <span className="text-fg-muted">
                      {entry.entity_type}
                      {entry.entity_id === null ? "" : ` ${entry.entity_id}`}
                    </span>
                    <span className="text-fg-muted">
                      {entry.actor_name ?? entry.actor_email ?? entry.actor_type} ·{" "}
                      {when(entry.occurred_at)}
                    </span>
                  </summary>
                  <dl className="grid gap-x-6 gap-y-2 pt-3 text-sm sm:grid-cols-[max-content_1fr]">
                    <dt className="text-fg-muted">Who</dt>
                    <dd className="break-all">
                      {entry.actor_id === null ? (
                        entry.actor_type
                      ) : (
                        <Link href={`/audit?actor_id=${entry.actor_id}`}>
                          {entry.actor_email ?? entry.actor_id}
                        </Link>
                      )}
                    </dd>
                    <dt className="text-fg-muted">From</dt>
                    <dd className="break-all">
                      {entry.ip_address ?? "unknown IP"} · {entry.user_agent ?? "unknown device"}
                    </dd>
                    <dt className="text-fg-muted">Request</dt>
                    <dd className="font-mono break-all">{entry.request_id ?? "—"}</dd>
                    {entry.before === null ? null : (
                      <>
                        <dt className="text-fg-muted">Before</dt>
                        <dd>
                          <pre className="overflow-x-auto font-mono text-xs">
                            {json(entry.before)}
                          </pre>
                        </dd>
                      </>
                    )}
                    {entry.after === null ? null : (
                      <>
                        <dt className="text-fg-muted">After</dt>
                        <dd>
                          <pre className="overflow-x-auto font-mono text-xs">
                            {json(entry.after)}
                          </pre>
                        </dd>
                      </>
                    )}
                  </dl>
                </details>
              </li>
            ))}
          </ul>
        )}
        {page.next_cursor === null ? null : (
          <Link href={nextLink(page.next_cursor)} rel="next" className="self-end">
            Older entries →
          </Link>
        )}
      </Section>
    </main>
  );
}
