import { accessToken, csrfToken, requestContext, serverApi } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { bagTotals } from "@/components/order-summary";
import { StreamedRegion } from "@/components/streamed-region";
import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { getBag, type Bag } from "@/lib/bag";
import { currentOwner, ownerApi } from "@/lib/customization";
import { GST_STATES } from "@/lib/gst-states";

import { CheckoutForm, type CheckoutAddress } from "./checkout-form.tsx";

export const metadata: Metadata = { title: "Checkout", robots: { index: false, follow: false } };

interface Prefill {
  readonly email: string;
  readonly name: string;
  readonly address: CheckoutAddress | null;
}

/**
 * The signed-in customer's email, name and default delivery address to start the form with;
 * empty for guests. Saved addresses are validated as checkout validates them (ADR 0018).
 */
async function prefill(): Promise<Prefill> {
  const token = await accessToken(authConfig);
  if (token === undefined) return { email: "", name: "", address: null };
  const api = serverApi(authConfig, await requestContext(), token);
  const [me, saved] = await Promise.all([
    api.GET("/auth/me").catch(() => undefined),
    api.GET("/account/addresses").catch(() => undefined),
  ]);
  const chosen = saved?.data?.find((a) => a.default_shipping && a.state_code !== null);
  const address =
    chosen === undefined || chosen.state_code === null
      ? null
      : {
          full_name: chosen.full_name,
          phone: chosen.phone.replace(/^\+91/, ""),
          line1: chosen.line1,
          line2: chosen.line2 ?? "",
          landmark: chosen.landmark ?? "",
          city: chosen.city,
          postal_code: chosen.postal_code,
          state_code: chosen.state_code,
        };
  return { email: me?.data?.email ?? "", name: me?.data?.full_name ?? "", address };
}

/** Totals for the prefilled state (shipping and GST depend on it), so the form opens right. */
async function quotedFor(stateCode: string | undefined): Promise<Bag["totals"] | null> {
  if (stateCode === undefined) return null;
  const owner = await currentOwner(false);
  if (owner === null) return null;
  const quote = await ownerApi(owner)
    .POST("/checkout/quote", { body: { state_code: stateCode } })
    .catch(() => undefined);
  return quote?.data?.cart.totals ?? null;
}

async function CheckoutContent(): Promise<ReactNode> {
  const bag = await getBag();
  if (bag === null || bag.lines.length === 0 || !bag.ready) redirect("/bag");
  const csrf = await csrfToken(authConfig);
  const start = await prefill();
  const quoted = await quotedFor(start.address?.state_code);
  return (
    <CheckoutForm
      bag={bag}
      totals={bagTotals(quoted ?? bag.totals)}
      address={quoted === null ? null : start.address}
      csrf={csrf}
      siteKey={env.TURNSTILE_SITE_KEY}
      email={start.email}
      name={start.name}
      states={GST_STATES.map((state) => ({ value: state.code, label: state.name }))}
    />
  );
}

export default function CheckoutPage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-6xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <h1 className="text-4xl sm:text-5xl">Checkout</h1>
      <StreamedRegion label="Loading checkout">
        <CheckoutContent />
      </StreamedRegion>
    </main>
  );
}
