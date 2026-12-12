import { accessToken, csrfToken, requestContext, serverApi } from "@repo/auth";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { bagTotals } from "@/components/order-summary";
import { StreamedRegion } from "@/components/streamed-region";
import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { getBag } from "@/lib/bag";
import { GST_STATES } from "@/lib/gst-states";

import { CheckoutForm } from "./checkout-form.tsx";

export const metadata: Metadata = { title: "Checkout", robots: { index: false, follow: false } };

/** The signed-in customer's email and name to start the form with; empty for guests. */
async function prefill(): Promise<{ email: string; name: string }> {
  const token = await accessToken(authConfig);
  if (token === undefined) return { email: "", name: "" };
  const me = await serverApi(authConfig, await requestContext(), token)
    .GET("/auth/me")
    .catch(() => undefined);
  return { email: me?.data?.email ?? "", name: me?.data?.full_name ?? "" };
}

async function CheckoutContent(): Promise<ReactNode> {
  const bag = await getBag();
  if (bag === null || bag.lines.length === 0 || !bag.ready) redirect("/bag");
  const csrf = await csrfToken(authConfig);
  const start = await prefill();
  return (
    <CheckoutForm
      bag={bag}
      totals={bagTotals(bag.totals)}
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
    <main id="main" className="mx-auto flex max-w-6xl flex-col gap-10 px-6 py-10 sm:py-14">
      <h1 className="text-4xl sm:text-5xl">Checkout</h1>
      <StreamedRegion label="Loading checkout">
        <CheckoutContent />
      </StreamedRegion>
    </main>
  );
}
