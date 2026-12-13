import type { Schemas } from "@/lib/admin-api";

/** Labels for campaigns and suppressions, shared by their pages. */

export const CAMPAIGN_STATUS: Record<Schemas["CampaignStatus"], string> = {
  draft: "Draft",
  sending: "Sending",
  sent: "Sent",
  cancelled: "Stopped",
};

export const SUPPRESSION_REASON: Record<Schemas["SuppressionReason"], string> = {
  bounce: "Bounced",
  complaint: "Complaint",
  manual: "Added by staff",
};
