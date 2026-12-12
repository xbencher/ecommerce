"use client";

import { Button, buttonClassName, Checkbox, Input, Select } from "@repo/ui";
import Image from "next/image";
import Link from "next/link";
import { useState, useTransition, type ReactNode } from "react";

import { OrderSummary, type SummaryTotals } from "@/components/order-summary";
import type { ActionResult } from "@/lib/action-result";
import type { Bag, BagLine } from "@/lib/bag";
import { money } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

import { applyCoupon, changeLine, removeCoupon, removeLine } from "./actions.ts";

const QUANTITIES = Array.from({ length: 20 }, (_, index) => {
  const value = String(index + 1);
  return { value, label: value };
});

interface Run {
  readonly pending: boolean;
  readonly problem: string | null;
  readonly run: (action: () => Promise<ActionResult<Bag>>) => void;
}

/** Runs one action at a time and keeps its refusal; the page re-renders itself on success. */
function useRun(): Run {
  const [pending, start] = useTransition();
  const [problem, setProblem] = useState<string | null>(null);
  return {
    pending,
    problem,
    run: (action) => {
      start(async () => {
        const result = await action();
        setProblem(result.ok ? null : result.message);
      });
    },
  };
}

function LineView({
  line,
  currency,
  wrapPrice,
  csrf,
}: {
  readonly line: BagLine;
  readonly currency: string;
  readonly wrapPrice: number;
  readonly csrf: string;
}): ReactNode {
  const { pending, problem, run } = useRun();
  const [message, setMessage] = useState(line.gift_message ?? "");
  const change = (quantity: number, giftWrap: boolean, giftMessage: string) => {
    run(() => changeLine(csrf, line.id, { quantity, giftWrap, giftMessage }));
  };
  const title =
    line.product_path === null ? (
      line.product_name
    ) : (
      <Link href={storefrontHref(line.product_path)} className="text-fg no-underline">
        {line.product_name}
      </Link>
    );
  return (
    <li
      aria-busy={pending}
      className="grid grid-cols-[6rem_1fr] gap-5 border-b border-border py-6 sm:grid-cols-[8rem_1fr]"
    >
      <div className="aspect-[4/5] overflow-hidden bg-surface-raised">
        {line.image === null ? null : (
          <Image
            src={line.image.url}
            alt={line.image.alt}
            width={line.image.width}
            height={line.image.height}
            sizes="8rem"
            className="size-full object-cover"
          />
        )}
      </div>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xl">{title}</h2>
          <p className="tabular-nums">{money(line.line_total_minor, currency)}</p>
        </div>
        <p className="text-sm text-fg-muted">
          {[line.variant_label, line.design_name, `${money(line.unit_price_minor, currency)} each`]
            .filter((part) => part !== null && part !== "")
            .join(" · ")}
        </p>
        {line.design_lines.length === 0 ? null : (
          <ul className="text-sm text-fg-muted">
            {line.design_lines.map((label) => (
              <li key={label}>{label}</li>
            ))}
          </ul>
        )}
        {line.issue === null ? null : (
          <p role="alert" className="text-error">
            {line.issue}
          </p>
        )}
        <div className="flex flex-wrap items-end gap-4">
          <Select
            label="Quantity"
            className="w-28"
            options={QUANTITIES}
            value={String(line.quantity)}
            disabled={pending}
            onChange={(event) => {
              change(Number(event.target.value), line.gift_wrap, message);
            }}
          />
          <Button
            type="button"
            variant="ghost"
            disabled={pending}
            onClick={() => {
              run(() => removeLine(csrf, line.id));
            }}
          >
            Remove
          </Button>
        </div>
        <Checkbox
          label={`Gift wrap (${money(wrapPrice, currency)} each)`}
          checked={line.gift_wrap}
          disabled={pending}
          onChange={(event) => {
            change(line.quantity, event.target.checked, message);
          }}
        />
        {line.gift_wrap ? (
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              change(line.quantity, true, message);
            }}
          >
            <Input
              label="Gift note (optional)"
              className="min-w-64 flex-1"
              value={message}
              maxLength={300}
              onChange={(event) => {
                setMessage(event.target.value);
              }}
            />
            <Button type="submit" variant="secondary" disabled={pending}>
              Save note
            </Button>
          </form>
        ) : null}
        {problem === null ? null : (
          <p role="alert" className="text-error">
            {problem}
          </p>
        )}
      </div>
    </li>
  );
}

function CouponForm({ bag, csrf }: { readonly bag: Bag; readonly csrf: string }): ReactNode {
  const { pending, problem, run } = useRun();
  const [code, setCode] = useState("");
  if (bag.coupon_code !== null) {
    return (
      <div className="flex flex-col gap-2">
        <p className="flex items-center justify-between gap-4">
          <span>
            Code <strong>{bag.coupon_code}</strong>
          </span>
          <Button
            type="button"
            variant="ghost"
            loading={pending}
            onClick={() => {
              run(() => removeCoupon(csrf));
            }}
          >
            Remove
          </Button>
        </p>
        {bag.coupon_issue === null ? null : (
          <p role="alert" className="text-error">
            {bag.coupon_issue}
          </p>
        )}
      </div>
    );
  }
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        run(() => applyCoupon(csrf, code));
      }}
    >
      <div className="flex items-end gap-3">
        <Input
          label="Gift card or offer code"
          className="flex-1"
          value={code}
          maxLength={40}
          autoComplete="off"
          autoCapitalize="characters"
          onChange={(event) => {
            setCode(event.target.value);
          }}
        />
        <Button type="submit" variant="secondary" loading={pending} disabled={code.trim() === ""}>
          Apply
        </Button>
      </div>
      {problem === null ? null : (
        <p role="alert" className="text-error">
          {problem}
        </p>
      )}
    </form>
  );
}

export function BagView({
  bag,
  totals,
  csrf,
}: {
  readonly bag: Bag;
  readonly totals: SummaryTotals;
  readonly csrf: string;
}): ReactNode {
  const gap = bag.totals.free_shipping_gap_minor;
  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:gap-16">
      <section aria-label="Pieces in your bag">
        <ul className="border-t border-border">
          {bag.lines.map((line) => (
            <LineView
              key={line.id}
              line={line}
              currency={totals.currency}
              wrapPrice={bag.gift_wrap_price_minor}
              csrf={csrf}
            />
          ))}
        </ul>
      </section>
      <aside
        aria-label="Order summary"
        className="flex flex-col gap-6 lg:sticky lg:top-8 lg:self-start"
      >
        <h2 className="text-2xl">Summary</h2>
        {gap === null || gap === 0 ? null : (
          <p className="text-sm">Add {money(gap, totals.currency)} more for free shipping.</p>
        )}
        <OrderSummary totals={totals} delivery={bag.delivery} couponCode={bag.coupon_code} />
        <CouponForm bag={bag} csrf={csrf} />
        {bag.ready ? (
          <Link href="/checkout" className={buttonClassName({ variant: "primary", size: "lg" })}>
            Checkout
          </Link>
        ) : (
          <p role="status" className="text-error">
            Please review the pieces marked above before checking out.
          </p>
        )}
        <p className="text-sm text-fg-muted">
          Prices include GST. Taxes are shown by state at checkout.
        </p>
      </aside>
    </div>
  );
}
