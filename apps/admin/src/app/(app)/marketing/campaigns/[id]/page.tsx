import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

import {
  cancelCampaign,
  deleteCampaign,
  sendCampaign,
  testCampaign,
  updateCampaign,
} from "../actions.ts";
import { CAMPAIGN_STATUS } from "../describe.ts";

export const metadata: Metadata = { title: "Campaign" };

export default async function CampaignPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  await requirePermission("newsletter:manage");
  const { id } = await params;
  const campaign = await must(
    (await adminApi()).GET("/admin/marketing/campaigns/{campaign_id}", {
      params: { path: { campaign_id: id } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  const { delivery } = campaign;
  const draft = campaign.status === "draft";
  const figures: [string, number][] = [
    ["Queued", delivery.queued],
    ["Waiting to send", delivery.pending],
    ["Sent", delivery.sent],
    ["Not sent", delivery.failed],
  ];
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/campaigns">← Campaigns</Link>}
        title={campaign.subject}
        description={
          draft
            ? `Would reach ${String(campaign.audience)} confirmed subscribers today.`
            : `Sent by ${campaign.sent_by ?? "former staff"}${campaign.sending_started_at === null ? "" : `, ${when(campaign.sending_started_at)}`}.`
        }
        actions={
          <Badge tone={campaign.status === "sending" ? "accent" : "neutral"}>
            {CAMPAIGN_STATUS[campaign.status]}
          </Badge>
        }
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Section id="text" title={draft ? "Edit" : "What was sent"}>
          {draft ? (
            <ActionForm
              action={updateCampaign.bind(null, campaign.id)}
              csrf={csrf}
              submitLabel="Save"
            >
              <input type="hidden" name="version" value={campaign.updated_at} />
              <Input
                label="Subject"
                name="subject"
                maxLength={150}
                defaultValue={campaign.subject}
                required
              />
              <Textarea
                label="Text"
                name="body"
                maxLength={20_000}
                rows={14}
                defaultValue={campaign.body}
                required
              />
            </ActionForm>
          ) : (
            <div className="flex flex-col gap-4 whitespace-pre-line">{campaign.body}</div>
          )}
        </Section>
        <aside className="flex flex-col gap-10">
          {draft ? (
            <Section
              id="send"
              title="Send"
              description="Save your changes first: what is sent is the version on this page."
            >
              <ActionForm
                action={testCampaign.bind(null, campaign.id)}
                csrf={csrf}
                submitLabel="Send me a test"
                variant="secondary"
              />
              <ActionForm
                action={sendCampaign.bind(null, campaign.id)}
                csrf={csrf}
                submitLabel={`Send to ${String(campaign.audience)} subscribers`}
                confirm={`Send “${campaign.subject}” to ${String(campaign.audience)} subscribers now? This cannot be undone.`}
              >
                <input type="hidden" name="version" value={campaign.updated_at} />
              </ActionForm>
              <ActionForm
                action={deleteCampaign.bind(null, campaign.id)}
                csrf={csrf}
                submitLabel="Delete draft"
                variant="ghost"
                confirm="Delete this draft?"
              />
            </Section>
          ) : (
            <Section
              id="delivery"
              title="Delivery"
              description="Sent and failed emails are cleared from this count after 30 and 90 days."
            >
              <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1">
                {figures.map(([label, value]) => (
                  <div key={label} className="contents">
                    <dt className="text-fg-muted">{label}</dt>
                    <dd className="text-right tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              {campaign.status === "sending" ? (
                <ActionForm
                  action={cancelCampaign.bind(null, campaign.id)}
                  csrf={csrf}
                  submitLabel="Stop sending"
                  variant="secondary"
                  confirm="Stop this campaign? Emails already sent cannot be recalled."
                />
              ) : null}
            </Section>
          )}
        </aside>
      </div>
    </main>
  );
}
