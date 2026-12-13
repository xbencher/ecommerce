import type { Schemas } from "@/lib/admin-api";

export type Template = Schemas["Template"];

export const TEMPLATES: Record<Template, string> = {
  order_confirmed: "Order confirmed",
  proof_ready: "Proof ready to approve",
  design_rejected: "Design cannot be made",
  production_started: "Production started",
  order_shipped: "Order shipped",
  order_delivered: "Order delivered",
  order_cancelled: "Order cancelled",
  refund_processed: "Refund processed",
  verify_email: "Confirm email address",
  reset_password: "Reset password",
  account_exists: "Account already exists",
  password_changed: "Password changed",
  low_stock: "Low stock (staff)",
  admin_invite: "Admin invitation (staff)",
  staff_credentials_changed: "Admin password changed (staff)",
  newsletter_confirm: "Newsletter confirmation",
  gift_card: "Gift card",
  newsletter_campaign: "Newsletter campaign",
};

export function isTemplate(value: string): value is Template {
  return value in TEMPLATES;
}
