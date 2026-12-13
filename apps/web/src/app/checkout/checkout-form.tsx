"use client";

import { Turnstile, TURNSTILE_RESPONSE_FIELD } from "@repo/auth/turnstile";
import { Button, Input, Select } from "@repo/ui";
import { useRouter } from "next/navigation";
import { useState, useTransition, type ReactNode } from "react";

import { OrderSummary, bagTotals, type SummaryTotals } from "@/components/order-summary";
import type { Bag } from "@/lib/bag";
import { money } from "@/lib/format";

import {
  confirmPayment,
  placeOrder,
  quoteCheckout,
  reopenPayment,
  type Placed,
} from "./actions.ts";

const ATTEMPT_KEY = "checkout-attempt";
// Codes that mean the bag changed under the shopper: show the new prices, start a new attempt.
const RECHECK = new Set([
  "price_changed",
  "cart_changed",
  "not_purchasable",
  "coupon_invalid",
  "gift_card_invalid",
]);

/**
 * One key per checkout attempt, kept for the tab's life: a double click, a retry after a
 * dropped connection or a reload returns the same order. It changes once the API has refused
 * the attempt or the order is paid.
 */
function attemptKey(): string {
  const kept = sessionStorage.getItem(ATTEMPT_KEY);
  if (kept !== null && /^[A-Za-z0-9_-]{16,64}$/.test(kept)) return kept;
  const fresh = crypto.randomUUID().replaceAll("-", "");
  sessionStorage.setItem(ATTEMPT_KEY, fresh);
  return fresh;
}

function newAttempt(): void {
  sessionStorage.removeItem(ATTEMPT_KEY);
}

function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

/** A saved address to start the form with (the customer's default delivery address). */
export interface CheckoutAddress {
  readonly full_name: string;
  readonly phone: string;
  readonly line1: string;
  readonly line2: string;
  readonly landmark: string;
  readonly city: string;
  readonly postal_code: string;
  readonly state_code: string;
}

export interface CheckoutFormProps {
  readonly bag: Bag;
  readonly totals: SummaryTotals;
  readonly csrf: string;
  readonly siteKey: string;
  readonly email: string;
  readonly name: string;
  /** Totals above are already quoted for this address's state. */
  readonly address: CheckoutAddress | null;
  /** Delivery states, from the server (kept out of the JavaScript bundle). */
  readonly states: readonly { readonly value: string; readonly label: string }[];
}

export function CheckoutForm(props: CheckoutFormProps): ReactNode {
  const { bag, csrf, siteKey } = props;
  const router = useRouter();
  const [totals, setTotals] = useState(props.totals);
  const [stateCode, setStateCode] = useState(props.address?.state_code ?? "");
  const [problem, setProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [unpaid, setUnpaid] = useState<Placed | null>(null);
  const [pending, start] = useTransition();

  function quote(code: string): void {
    setStateCode(code);
    if (code === "") return;
    start(async () => {
      const result = await quoteCheckout(csrf, code);
      if (result.ok) setTotals(bagTotals(result.data.cart.totals));
      else setProblem(result.message);
    });
  }

  async function pay(placed: Placed): Promise<void> {
    const sheet = placed.payment;
    if (sheet === null) {
      // A gift card paid for all of it: the order is already paid.
      newAttempt();
      router.push(`/orders/${placed.order_id}`);
      return;
    }
    // Loaded on the first Pay press, not with the page: it is only needed to open the sheet.
    const { openPaymentSheet } = await import("@/lib/razorpay-checkout");
    const opened = await openPaymentSheet(sheet, {
      dismissed: () => {
        setUnpaid(placed);
        setNotice("Payment was not completed. Your order is held for a short while.");
      },
      paid: (response) => {
        start(async () => {
          setNotice("Confirming your payment…");
          const confirmed = await confirmPayment(csrf, placed.order_id, response);
          newAttempt();
          // Paid or still settling, the order page shows where it stands (and keeps checking).
          if (!confirmed.ok) setProblem(confirmed.message);
          router.push(`/orders/${placed.order_id}`);
        });
      },
    });
    if (!opened) {
      setUnpaid(placed);
      setProblem("The payment window could not be opened. Check your connection and try again.");
    }
  }

  function submit(form: FormData): void {
    setProblem(null);
    setNotice(null);
    start(async () => {
      const result = await placeOrder(csrf, attemptKey(), {
        email: text(form, "email"),
        expectedTotalMinor: totals.total_minor,
        expectedAmountDueMinor: totals.amount_due_minor,
        turnstileToken: text(form, TURNSTILE_RESPONSE_FIELD),
        shippingAddress: {
          full_name: text(form, "full_name"),
          phone: text(form, "phone"),
          line1: text(form, "line1"),
          line2: text(form, "line2"),
          landmark: text(form, "landmark"),
          city: text(form, "city"),
          state_code: text(form, "state_code"),
          postal_code: text(form, "postal_code"),
        },
      });
      setAttempt((count) => count + 1);
      if (!result.ok) {
        if (result.code !== undefined) newAttempt();
        setProblem(result.message);
        if (result.code !== undefined && RECHECK.has(result.code)) {
          // Show what changed: the lines (re-rendered) and the new total (re-quoted).
          router.refresh();
          const fresh = await quoteCheckout(csrf, stateCode);
          if (fresh.ok) setTotals(bagTotals(fresh.data.cart.totals));
        }
        return;
      }
      await pay(result.data);
    });
  }

  function retry(order: Placed): void {
    setProblem(null);
    setNotice(null);
    start(async () => {
      const result = await reopenPayment(csrf, order.order_id);
      if (!result.ok) {
        setProblem(result.message);
        return;
      }
      await pay(result.data);
    });
  }

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:gap-16">
      <form
        className="flex flex-col gap-8"
        onSubmit={(event) => {
          event.preventDefault();
          submit(new FormData(event.currentTarget));
        }}
      >
        <fieldset className="flex flex-col gap-5">
          <legend className="mb-4 text-2xl">Contact</legend>
          <Input
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            defaultValue={props.email}
            required
            maxLength={254}
          />
          <Input
            label="Mobile number"
            name="phone"
            type="tel"
            autoComplete="tel-national"
            inputMode="numeric"
            hint="10 digits. For delivery updates only."
            pattern="(\+91)?[6-9][0-9]{9}"
            required
            defaultValue={props.address?.phone ?? ""}
          />
        </fieldset>
        <fieldset className="flex flex-col gap-5">
          <legend className="mb-4 text-2xl">Delivery address</legend>
          <Input
            label="Full name"
            name="full_name"
            autoComplete="name"
            defaultValue={props.address?.full_name ?? props.name}
            required
            maxLength={120}
          />
          <Input
            label="Address"
            name="line1"
            autoComplete="address-line1"
            required
            maxLength={200}
            defaultValue={props.address?.line1 ?? ""}
          />
          <Input
            label="Apartment, suite, floor (optional)"
            name="line2"
            autoComplete="address-line2"
            maxLength={200}
            defaultValue={props.address?.line2 ?? ""}
          />
          <Input
            label="Landmark (optional)"
            name="landmark"
            maxLength={120}
            defaultValue={props.address?.landmark ?? ""}
          />
          <div className="grid gap-5 sm:grid-cols-2">
            <Input
              label="City"
              name="city"
              autoComplete="address-level2"
              required
              maxLength={100}
              defaultValue={props.address?.city ?? ""}
            />
            <Input
              label="PIN code"
              name="postal_code"
              autoComplete="postal-code"
              inputMode="numeric"
              pattern="[1-9][0-9]{5}"
              required
              defaultValue={props.address?.postal_code ?? ""}
            />
          </div>
          <Select
            label="State"
            name="state_code"
            autoComplete="address-level1"
            placeholder="Choose a state"
            options={props.states}
            value={stateCode}
            required
            onChange={(event) => {
              quote(event.target.value);
            }}
          />
        </fieldset>
        <Turnstile siteKey={siteKey} action="checkout" resetKey={attempt} />
        {problem === null ? null : (
          <p role="alert" className="text-error">
            {problem}
          </p>
        )}
        {notice === null ? null : (
          <p role="status" aria-live="polite">
            {notice}
          </p>
        )}
        {unpaid === null ? (
          <Button type="submit" size="lg" loading={pending} fullWidth>
            {totals.amount_due_minor === 0
              ? "Place order"
              : `Pay ${money(totals.amount_due_minor, totals.currency)}`}
          </Button>
        ) : (
          <Button
            type="button"
            size="lg"
            loading={pending}
            fullWidth
            onClick={() => {
              retry(unpaid);
            }}
          >
            Try paying again
          </Button>
        )}
        <p className="text-sm text-fg-muted">
          Payments are handled securely by Razorpay: cards, UPI, netbanking and wallets. We never
          see your card details.
        </p>
      </form>
      <aside
        aria-label="Order summary"
        className="flex flex-col gap-6 lg:sticky lg:top-8 lg:self-start"
      >
        <h2 className="text-2xl">Your order</h2>
        <ul className="flex flex-col gap-3 border-b border-border pb-4">
          {bag.lines.map((line) => (
            <li key={line.id} className="flex justify-between gap-4">
              <span>
                {line.product_name}
                {line.quantity > 1 ? ` × ${String(line.quantity)}` : ""}
                {line.variant_label === "" ? null : (
                  <span className="block text-sm text-fg-muted">{line.variant_label}</span>
                )}
              </span>
              <span className="tabular-nums">{money(line.line_total_minor, totals.currency)}</span>
            </li>
          ))}
        </ul>
        <OrderSummary
          totals={totals}
          delivery={bag.delivery}
          couponCode={bag.coupon_code}
          giftCardLast4={bag.gift_card?.code_last4 ?? null}
        />
        {stateCode === "" ? (
          <p className="text-sm text-fg-muted">Choose your state to see the GST breakdown.</p>
        ) : null}
      </aside>
    </div>
  );
}
