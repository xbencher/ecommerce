import { requestContext, serverApi } from "@repo/auth";
import { formatMoney, isCurrencyCode } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { getProductPage } from "@/lib/catalog";
import { getCustomizer } from "@/lib/customization";
import { reconcile, stateFromSpec } from "@/lib/design";
import { LETTERING_FONTS } from "@/lib/lettering-fonts";
import { storefrontHref } from "@/lib/routes";

import { SharedPreview } from "./shared-preview.tsx";

interface Props {
  readonly params: Promise<{ token: string }>;
}

const TOKEN = /^[A-Za-z0-9_-]{43}$/;
const PATH = /^\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([a-z0-9]+(?:-[a-z0-9]+)*)$/;

/** Share links are private-ish: never indexed, never cached, gone as soon as they are revoked. */
export const metadata: Metadata = {
  title: "A personalised design",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

async function load(token: string) {
  if (!TOKEN.test(token)) notFound();
  const result = await serverApi(authConfig, await requestContext()).GET(
    "/customization/shared/{token}",
    { params: { path: { token } } },
  );
  if (result.response.status === 404 || result.response.status === 422) notFound();
  if (result.data === undefined) {
    throw new Error(`Shared design API answered ${String(result.response.status)}`);
  }
  const design = result.data;
  const match = PATH.exec(design.product.path);
  const [, category = "", slug = ""] = match ?? [];
  const product = match === null ? null : await getProductPage(category, slug);
  const customizer = product === null ? null : await getCustomizer(product.id, category, slug);
  return { design, customizer };
}

export default function SharedDesignPage({ params }: Props): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <Suspense fallback={<p className="text-fg-muted">Opening the design…</p>}>
        <SharedDesign params={params} />
      </Suspense>
    </main>
  );
}

/** Per request: the link may have been revoked a moment ago. */
async function SharedDesign({ params }: Props): Promise<ReactNode> {
  const { design, customizer } = await load((await params).token);
  const currency = isCurrencyCode(design.currency) ? design.currency : "INR";
  const title = design.name ?? `A personalised ${design.product.name}`;
  return (
    <>
      <header className="flex flex-col gap-3">
        <p className="label-caps text-fg-muted">Shared with you · {env.BRAND_NAME}</p>
        <h1 className="text-4xl sm:text-5xl">{title}</h1>
      </header>
      <div className="grid gap-10 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:gap-16">
        {customizer === null ? (
          <p className="text-fg-muted">This piece is not available to personalise right now.</p>
        ) : (
          <SharedPreview
            customizer={customizer}
            fonts={LETTERING_FONTS}
            state={reconcile(
              customizer,
              stateFromSpec(design.spec, {
                variantId: design.variant_id,
                name: design.name,
                images: design.images,
              }),
            )}
          />
        )}
        <div className="flex flex-col gap-6">
          <p className="text-2xl tabular-nums">
            {formatMoney({ amountMinor: design.total_minor, currency })}
          </p>
          <p className="text-fg-muted">
            {design.product.name}, personalised. Every design is reviewed by our atelier before it
            is made.
          </p>
          <p>
            <Link href={storefrontHref(`${design.product.path}/customize`)}>
              Personalise your own
            </Link>
          </p>
        </div>
      </div>
    </>
  );
}
