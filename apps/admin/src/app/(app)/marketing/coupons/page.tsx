import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { countField } from "@/lib/form-values";
import { when } from "@/lib/operations";

import { createCoupon } from "../actions.ts";
import { ruleCategories } from "./categories.ts";
import { CouponFields } from "./coupon-fields.tsx";
import { describeDiscount } from "./describe.ts";

export const metadata: Metadata = { title: "Coupons" };

export default async function CouponsPage(): Promise<ReactNode> {
  await requirePermission("coupons:manage");
  const coupons = await must((await adminApi()).GET("/admin/marketing/coupons"));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Coupons"
        description="A coupon's code and discount are fixed once someone has used it."
      />
      <Section id="coupons" title="Codes">
        {coupons.length === 0 ? (
          <EmptyState title="No coupons yet" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {coupons.map((coupon) => (
              <li
                key={coupon.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <Link href={`/marketing/coupons/${coupon.id}`} className="font-mono">
                    {coupon.code}
                  </Link>
                  <span className="text-sm text-fg-muted">
                    {describeDiscount(coupon)} · used {coupon.redemptions}
                    {countField(coupon.usage_limit) === ""
                      ? ""
                      : ` of ${countField(coupon.usage_limit)}`}
                    {coupon.ends_at === null || coupon.ends_at === undefined
                      ? ""
                      : ` · ends ${when(coupon.ends_at)}`}
                  </span>
                </span>
                {coupon.is_active ? null : <Badge>Inactive</Badge>}
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section id="new" title="New coupon">
        <ActionForm
          action={createCoupon}
          csrf={await csrfToken(authConfig)}
          submitLabel="Create coupon"
        >
          <CouponFields categories={await ruleCategories()} />
        </ActionForm>
      </Section>
    </main>
  );
}
