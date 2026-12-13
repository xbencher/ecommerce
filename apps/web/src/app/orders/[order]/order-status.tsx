"use client";

import type { components } from "@repo/api-client";
import { Button } from "@repo/ui";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition, type ReactNode } from "react";

import { openPaymentSheet } from "@/lib/razorpay-checkout";

import { confirmPayment, reopenPayment } from "../../checkout/actions.ts";

type Status = components["schemas"]["OrderStatus"];
type PaymentStatus = components["schemas"]["PaymentStatus"];

const POLL_MS = 3000;
const POLL_LIMIT = 40; // about two minutes: payment webhooks normally land within seconds

const TIME = new Intl.DateTimeFormat("en-IN", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});

/**
 * Where an unpaid order stands. While a payment may still be settling (the shopper paid, the
 * provider has not told us yet) the page re-reads itself every few seconds for a while.
 */
export function OrderStatusPanel({
  orderId,
  status,
  paymentStatus,
  paymentDueAt,
  csrf,
}: {
  readonly orderId: string;
  readonly status: Status;
  readonly paymentStatus: PaymentStatus | null;
  readonly paymentDueAt: string | null;
  readonly csrf: string;
}): ReactNode {
  const router = useRouter();
  const [polls, setPolls] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const settling = status === "pending_payment" && paymentStatus !== "failed";

  useEffect(() => {
    if (!settling || polls >= POLL_LIMIT) return;
    const timer = window.setTimeout(() => {
      setPolls((count) => count + 1);
      router.refresh();
    }, POLL_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [settling, polls, router]);

  if (status !== "pending_payment") {
    if (status === "cancelled") {
      return (
        <p role="status" className="border-l-2 border-current pl-4">
          This order was cancelled. If you were charged for it, our team will refund you in full;
          there is nothing you need to do.
        </p>
      );
    }
    return (
      <p role="status" className="border-l-2 border-current pl-4">
        Payment received. You can follow your order on this page.
      </p>
    );
  }

  function payNow(): void {
    setProblem(null);
    start(async () => {
      const session = await reopenPayment(csrf, orderId);
      if (!session.ok) {
        setProblem(session.message);
        return;
      }
      const sheet = session.data.payment;
      if (sheet === null) {
        // Nothing left to pay (a gift card covered it): show where the order stands.
        router.refresh();
        return;
      }
      const opened = await openPaymentSheet(sheet, {
        dismissed: () => undefined,
        paid: (response) => {
          start(async () => {
            const confirmed = await confirmPayment(csrf, orderId, response);
            if (!confirmed.ok) setProblem(confirmed.message);
            setPolls(0);
            router.refresh();
          });
        },
      });
      if (!opened) setProblem("The payment window could not be opened. Please try again.");
    });
  }

  return (
    <div className="flex flex-col gap-4 border-l-2 border-current pl-4">
      <p role="status" aria-live="polite">
        {settling && polls < POLL_LIMIT
          ? "Checking your payment with the bank…"
          : "We have not received payment for this order yet."}
        {paymentDueAt === null
          ? null
          : ` The pieces are held for you until ${TIME.format(new Date(paymentDueAt))}.`}
      </p>
      <div>
        <Button type="button" loading={pending} onClick={payNow}>
          Complete payment
        </Button>
      </div>
      {problem === null ? null : (
        <p role="alert" className="text-error">
          {problem}
        </p>
      )}
    </div>
  );
}
