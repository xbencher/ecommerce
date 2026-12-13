import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

import { createCampaign } from "./actions.ts";
import { CAMPAIGN_STATUS } from "./describe.ts";

export const metadata: Metadata = { title: "Campaigns" };

export default async function CampaignsPage(): Promise<ReactNode> {
  await requirePermission("newsletter:manage");
  const campaigns = await must((await adminApi()).GET("/admin/marketing/campaigns"));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Campaigns"
        description="Newsletters to confirmed subscribers. Every email has a one-click unsubscribe; addresses that bounce or complain are left out."
        actions={<Link href="/marketing/suppressions">Suppressed addresses</Link>}
      />
      <Section id="campaigns" title="Campaigns">
        {campaigns.length === 0 ? (
          <EmptyState title="No campaigns yet" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {campaigns.map((campaign) => (
              <li
                key={campaign.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <Link href={`/marketing/campaigns/${campaign.id}`}>{campaign.subject}</Link>
                  <span className="text-sm text-fg-muted">
                    Written {when(campaign.created_at)}
                    {campaign.finished_at === null
                      ? ""
                      : ` · finished ${when(campaign.finished_at)} · ${String(campaign.queued)} emails`}
                  </span>
                </span>
                <Badge tone={campaign.status === "sending" ? "accent" : "neutral"}>
                  {CAMPAIGN_STATUS[campaign.status]}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section
        id="new"
        title="New campaign"
        description="Plain text: leave a blank line between paragraphs. You can send yourself a test before it goes out."
      >
        <ActionForm
          action={createCampaign}
          csrf={await csrfToken(authConfig)}
          submitLabel="Save draft"
        >
          <Input label="Subject" name="subject" maxLength={150} required />
          <Textarea label="Text" name="body" maxLength={20_000} rows={12} required />
        </ActionForm>
      </Section>
    </main>
  );
}
