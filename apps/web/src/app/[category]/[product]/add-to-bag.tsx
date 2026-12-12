"use client";

import { Button, buttonClassName, Select } from "@repo/ui";
import Link from "next/link";
import { useState, useTransition, type ReactNode } from "react";

import { addToBag } from "../../bag/actions.ts";

export interface BagChoice {
  readonly id: string;
  readonly label: string;
}

const QUANTITIES = Array.from({ length: 10 }, (_, index) => {
  const value = String(index + 1);
  return { value, label: value };
});

/**
 * Adds a ready-stock piece to the bag. Stock is not on the (cached) page: the API checks it
 * when the piece is added and says so if there are not enough.
 */
export function AddToBag({
  choices,
  csrf,
}: {
  readonly choices: readonly BagChoice[];
  /** Null in the cached shell: the same form, inactive until the visitor's token arrives. */
  readonly csrf: string | null;
}): ReactNode {
  const [variantId, setVariantId] = useState(choices.length === 1 ? (choices[0]?.id ?? "") : "");
  const [quantity, setQuantity] = useState("1");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, start] = useTransition();
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (csrf === null) return;
        if (variantId === "") {
          setMessage({ ok: false, text: "Choose an option first." });
          return;
        }
        start(async () => {
          const result = await addToBag(csrf, { variantId, quantity: Number(quantity) });
          setMessage(
            result.ok
              ? { ok: true, text: "Added to your bag." }
              : { ok: false, text: result.message },
          );
        });
      }}
    >
      <div className="flex flex-wrap items-end gap-4">
        {choices.length > 1 ? (
          <Select
            label="Option"
            className="min-w-48 flex-1"
            placeholder="Choose"
            options={choices.map((choice) => ({ value: choice.id, label: choice.label }))}
            value={variantId}
            onChange={(event) => {
              setVariantId(event.target.value);
            }}
          />
        ) : null}
        <Select
          label="Quantity"
          className="w-28"
          options={QUANTITIES}
          value={quantity}
          onChange={(event) => {
            setQuantity(event.target.value);
          }}
        />
      </div>
      <Button type="submit" size="lg" loading={pending} disabled={csrf === null} fullWidth>
        Add to bag
      </Button>
      {message === null ? null : (
        <p role={message.ok ? "status" : "alert"} className={message.ok ? "" : "text-error"}>
          {message.text}{" "}
          {message.ok ? (
            <Link href="/bag" className={buttonClassName({ variant: "ghost" })}>
              View bag
            </Link>
          ) : null}
        </p>
      )}
    </form>
  );
}
