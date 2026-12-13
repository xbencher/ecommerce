import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { countField } from "@/lib/form-values";
import { rupeesField } from "@/lib/money-input";

import {
  saveCheckout,
  saveContact,
  saveLegalEntity,
  saveModeration,
  saveShipping,
  saveShippingZones,
} from "./actions.ts";
import { TEMPLATES } from "./templates.ts";
import { ZoneFields } from "./zone-fields.tsx";

export const metadata: Metadata = { title: "Settings" };

export default async function SettingsPage(): Promise<ReactNode> {
  const profile = await requirePermission("settings:read");
  const settings = await must((await adminApi()).GET("/admin/settings"));
  const csrf = await csrfToken(authConfig);
  const editable = can(profile, "settings:update");
  const taxes = can(profile, "taxes:manage");
  const { contact, legal_entity: legal, shipping, checkout, moderation, payments } = settings;
  const zones = settings.shipping_zones;
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title="Settings"
        description={`${settings.brand_name} · prices in ${settings.currency}. Each section saves on its own; if someone else saved it meanwhile, reload to see their change.`}
      />

      <Section
        id="contact"
        title="Store contact"
        description="Shown to customers in emails and on the storefront."
      >
        <ActionForm
          action={saveContact}
          csrf={csrf}
          submitLabel="Save contact"
          className="grid gap-4 md:grid-cols-2"
        >
          <input type="hidden" name="version" value={contact.version ?? ""} />
          <Input
            label="Support email"
            name="support_email"
            type="email"
            maxLength={254}
            defaultValue={contact.value?.support_email ?? ""}
            required
            disabled={!editable}
          />
          <Input
            label="Support phone"
            name="support_phone"
            type="tel"
            maxLength={20}
            defaultValue={contact.value?.support_phone ?? ""}
            disabled={!editable}
          />
        </ActionForm>
      </Section>

      <Section
        id="legal"
        title="Legal entity and GST"
        description="Printed on every tax invoice. The state code decides CGST + SGST or IGST; invoices already issued keep the details they were issued with."
      >
        <ActionForm
          action={saveLegalEntity}
          csrf={csrf}
          submitLabel="Save legal entity"
          className="grid gap-4 md:grid-cols-2"
        >
          <input type="hidden" name="version" value={legal.version ?? ""} />
          <Input
            label="Legal name"
            name="legal_name"
            maxLength={120}
            defaultValue={legal.value?.legal_name ?? ""}
            required
            disabled={!taxes}
          />
          <Input
            label="GSTIN"
            name="gstin"
            maxLength={15}
            defaultValue={legal.value?.gstin ?? ""}
            required
            disabled={!taxes}
          />
          <Textarea
            label="Address"
            name="address"
            rows={3}
            hint="One to four lines."
            defaultValue={(legal.value?.address_lines ?? []).join("\n")}
            required
            disabled={!taxes}
          />
          <div className="grid gap-4">
            <Input
              label="City"
              name="city"
              maxLength={80}
              defaultValue={legal.value?.city ?? ""}
              required
              disabled={!taxes}
            />
            <div className="grid grid-cols-2 gap-4">
              <Input
                label="State code"
                name="state_code"
                inputMode="numeric"
                maxLength={2}
                hint="e.g. 08 for Rajasthan"
                defaultValue={legal.value?.state_code ?? ""}
                required
                disabled={!taxes}
              />
              <Input
                label="PIN code"
                name="postcode"
                inputMode="numeric"
                maxLength={6}
                defaultValue={legal.value?.postcode ?? ""}
                required
                disabled={!taxes}
              />
            </div>
          </div>
          <Input
            label="Invoice email"
            name="email"
            type="email"
            maxLength={254}
            defaultValue={legal.value?.email ?? ""}
            required
            disabled={!taxes}
          />
        </ActionForm>
      </Section>

      <Section
        id="shipping"
        title="Shipping"
        description="The standard rate across India, free above a bag total if you set one. States in a shipping zone use the zone's rates instead."
      >
        <ActionForm
          action={saveShipping}
          csrf={csrf}
          submitLabel="Save shipping"
          className="grid gap-4 md:grid-cols-2"
        >
          <input type="hidden" name="version" value={shipping.version ?? ""} />
          <Input
            label="Flat rate (₹)"
            name="flat_rate"
            inputMode="decimal"
            defaultValue={rupeesField(shipping.value?.flat_rate_minor)}
            required
            disabled={!editable}
          />
          <Input
            label="Free above (₹)"
            name="free_over"
            inputMode="decimal"
            hint="Empty: never free."
            defaultValue={rupeesField(shipping.value?.free_over_minor)}
            disabled={!editable}
          />
          <Input
            label="Delivery days, fewest"
            name="transit_days_min"
            inputMode="numeric"
            defaultValue={countField(shipping.value?.transit_days_min)}
            required
            disabled={!editable}
          />
          <Input
            label="Delivery days, most"
            name="transit_days_max"
            inputMode="numeric"
            defaultValue={countField(shipping.value?.transit_days_max)}
            required
            disabled={!editable}
          />
        </ActionForm>
      </Section>

      <Section
        id="shipping-zones"
        title="Shipping zones"
        description="Different rates and delivery times for chosen states, such as the north-east or the islands. Shoppers see the zone's rate once they enter a delivery address."
      >
        <ActionForm
          action={saveShippingZones}
          csrf={csrf}
          submitLabel="Save shipping zones"
          className="flex flex-col gap-6"
        >
          <input type="hidden" name="version" value={zones.version ?? ""} />
          <ZoneFields
            zones={zones.value?.zones ?? []}
            states={settings.gst_states}
            disabled={!editable}
          />
        </ActionForm>
      </Section>

      <Section id="checkout" title="Checkout">
        <ActionForm
          action={saveCheckout}
          csrf={csrf}
          submitLabel="Save checkout"
          className="grid gap-4 md:grid-cols-2"
        >
          <input type="hidden" name="version" value={checkout.version ?? ""} />
          <Input
            label="Gift wrap (₹)"
            name="gift_wrap"
            inputMode="decimal"
            defaultValue={rupeesField(checkout.value?.gift_wrap_minor)}
            required
            disabled={!editable}
          />
          <Input
            label="Payment window (minutes)"
            name="payment_window_minutes"
            inputMode="numeric"
            hint="How long stock is held for an unpaid order: 10 to 120."
            defaultValue={countField(checkout.value?.payment_window_minutes)}
            required
            disabled={!editable}
          />
        </ActionForm>
      </Section>

      <Section
        id="payments"
        title="Payments"
        description="Razorpay keys live in the server environment, never in the database or this screen."
      >
        <p className="flex flex-wrap items-center gap-3">
          Razorpay
          <Badge tone={payments.configured ? "accent" : "sale"}>
            {payments.configured
              ? `Connected (${payments.mode === "live" ? "live" : "test"} mode)`
              : "Not configured"}
          </Badge>
          {payments.key_id_hint === null ? null : (
            <span className="font-mono text-fg-muted">{payments.key_id_hint}</span>
          )}
        </p>
      </Section>

      <Section
        id="moderation"
        title="Banned words"
        description="Added to the built-in list for personalisation text. Customers see a polite refusal; matching ignores case and spacing tricks."
      >
        <ActionForm action={saveModeration} csrf={csrf} submitLabel="Save banned words">
          <input type="hidden" name="version" value={moderation.version ?? ""} />
          <Textarea
            label="Words"
            name="extra_terms"
            rows={4}
            hint="Separate with commas or new lines; letters only."
            defaultValue={(moderation.value?.extra_terms ?? []).join(", ")}
            disabled={!editable}
          />
        </ActionForm>
      </Section>

      <Section
        id="emails"
        title="Email templates"
        description="Templates are part of the code: reviewed, tested and escaped. Preview each with sample data."
      >
        <ul className="grid gap-x-8 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(TEMPLATES).map(([key, label]) => (
            <li key={key}>
              <Link href={`/settings/emails/${key}`}>{label}</Link>
            </li>
          ))}
        </ul>
      </Section>
    </main>
  );
}
