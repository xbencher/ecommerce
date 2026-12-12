import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { deleteCoupon, updateCoupon } from "../../actions.ts";
import { ruleCategories } from "../categories.ts";
import { CouponFields } from "../coupon-fields.tsx";

export const metadata: Metadata = { title: "Coupon" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function CouponPage({ params }: Props): Promise<ReactNode> {
  await requirePermission("coupons:manage");
  const { id } = await params;
  const coupons = await must((await adminApi()).GET("/admin/marketing/coupons"));
  const coupon = coupons.find((c) => c.id === id);
  if (coupon === undefined) notFound();
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/coupons">← Coupons</Link>}
        title={coupon.code}
        description={`Used ${String(coupon.redemptions)} time(s).`}
      />
      <Section id="details" title="Details">
        <ActionForm action={updateCoupon.bind(null, coupon.id)} csrf={csrf} submitLabel="Save">
          <input type="hidden" name="version" value={coupon.updated_at} />
          <CouponFields coupon={coupon} categories={await ruleCategories()} />
        </ActionForm>
      </Section>
      <Section
        id="delete"
        title="Delete"
        description="Orders that used it keep their record. The code becomes free to reuse."
      >
        <ActionForm
          action={deleteCoupon.bind(null, coupon.id)}
          csrf={csrf}
          submitLabel="Delete coupon"
          variant="secondary"
          confirm={`Delete ${coupon.code}?`}
        />
      </Section>
    </main>
  );
}
