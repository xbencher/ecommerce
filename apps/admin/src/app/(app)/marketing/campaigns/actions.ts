"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { mutate, text } from "@/lib/mutation";

/** Newsletter campaigns and the suppression list, as the signed-in admin (ADR 0020). */

const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const CAMPAIGNS = "/marketing/campaigns";
const SUPPRESSIONS = "/marketing/suppressions";
const campaignSchema = z.object({
  subject: z.string().trim().min(1).max(150),
  body: z.string().trim().min(1).max(20_000),
});
const INVALID = "Add a subject (up to 150 characters) and the text (up to 20,000).";

function campaign(form: FormData): unknown {
  return { subject: text(form, "subject"), body: text(form, "body") };
}

export async function createCampaign(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: campaignSchema,
    read: campaign,
    invalid: INVALID,
    call: (api, input) => api.POST("/admin/marketing/campaigns", { body: input }),
    revalidate: [CAMPAIGNS],
    next: (made) => `${CAMPAIGNS}/${made.id}`,
  });
}

export async function updateCampaign(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ id: uuid, value: campaignSchema, version }),
    read: (f) => ({ id, value: campaign(f), version: text(f, "version") }),
    invalid: INVALID,
    call: (api, input) =>
      api.PUT("/admin/marketing/campaigns/{campaign_id}", {
        params: { path: { campaign_id: input.id } },
        body: { value: input.value, version: input.version },
      }),
    revalidate: [CAMPAIGNS, `${CAMPAIGNS}/${id}`],
  });
}

export async function testCampaign(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ id: uuid }),
    read: () => ({ id }),
    invalid: "This campaign could not be read. Reload the page.",
    call: (api, input) =>
      api.POST("/admin/marketing/campaigns/{campaign_id}/test", {
        params: { path: { campaign_id: input.id } },
      }),
    revalidate: [`${CAMPAIGNS}/${id}`],
    notice: "A test copy is on its way to your inbox.",
  });
}

export async function sendCampaign(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ id: uuid, version }),
    read: (f) => ({ id, version: text(f, "version") }),
    invalid: "This campaign could not be read. Reload the page.",
    call: (api, input) =>
      api.POST("/admin/marketing/campaigns/{campaign_id}/send", {
        params: { path: { campaign_id: input.id } },
        body: { version: input.version },
      }),
    revalidate: [CAMPAIGNS, `${CAMPAIGNS}/${id}`],
    notice: "Sending. Emails go out over the next few minutes; this page shows how far it got.",
  });
}

export async function cancelCampaign(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ id: uuid }),
    read: () => ({ id }),
    invalid: "This campaign could not be read. Reload the page.",
    call: (api, input) =>
      api.POST("/admin/marketing/campaigns/{campaign_id}/cancel", {
        params: { path: { campaign_id: input.id } },
      }),
    revalidate: [CAMPAIGNS, `${CAMPAIGNS}/${id}`],
    notice: "Stopped. Emails not yet sent will not go out.",
  });
}

export async function deleteCampaign(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ id: uuid }),
    read: () => ({ id }),
    invalid: "This campaign could not be read. Reload the page.",
    call: (api, input) =>
      api.DELETE("/admin/marketing/campaigns/{campaign_id}", {
        params: { path: { campaign_id: input.id } },
      }),
    revalidate: [CAMPAIGNS],
    redirectTo: CAMPAIGNS,
  });
}

export async function addSuppression(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ email: z.email().max(254), detail: z.string().trim().max(200) }),
    read: (f) => ({ email: text(f, "email"), detail: text(f, "detail") }),
    invalid: "Enter an email address (and, if you like, a short note up to 200 characters).",
    call: (api, input) => api.POST("/admin/marketing/suppressions", { body: input }),
    revalidate: [SUPPRESSIONS],
    notice: "Added. No more newsletters go to this address.",
  });
}

export async function removeSuppression(previous: FormState, form: FormData): Promise<FormState> {
  const id = text(form, "suppression_id");
  return mutate(previous, form, {
    schema: z.object({ id: uuid }),
    read: () => ({ id }),
    invalid: "This entry could not be read. Reload the page.",
    call: (api, input) =>
      api.DELETE("/admin/marketing/suppressions/{suppression_id}", {
        params: { path: { suppression_id: input.id } },
      }),
    revalidate: [SUPPRESSIONS],
    notice: "Removed. Newsletters can go to this address again if it is subscribed.",
  });
}
