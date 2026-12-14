import { formatMoney, isCurrencyCode } from "@repo/ui";
import { notFound } from "next/navigation";
import { ImageResponse } from "next/og";
import { palette } from "@repo/ui/tokens";

import { env } from "@/env";
import { getProductPage } from "@/lib/catalog";
import { ogPhoto } from "@/lib/og-photo";

export const alt = "Product photograph with its name and price";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/** Product share card: the admin-chosen (or first) photo beside the name and price. */
export default async function ProductOgImage({
  params,
}: {
  readonly params: Promise<{ category: string; product: string }>;
}): Promise<ImageResponse> {
  const { category, product } = await params;
  if (!SLUG.test(category) || !SLUG.test(product)) notFound();
  const page = await getProductPage(category, product);
  if (page === null) notFound();
  // A JPEG or PNG (WebP photos have a JPEG copy); null leaves the card typographic.
  const source = page.card_image_url;
  const photo = source === null ? null : await ogPhoto(source, page.id);
  const currency = isCurrencyCode(page.currency) ? page.currency : "INR";
  const prices = page.variants.map((variant) => variant.price_minor);
  const low = prices.length === 0 ? page.price_minor : Math.min(...prices);
  const price = formatMoney({ amountMinor: low, currency });
  return new ImageResponse(
    <div
      style={{
        display: "flex",
        width: "100%",
        height: "100%",
        background: palette.pearl,
        color: palette.onyx,
        borderBottom: `24px solid ${palette.blaze}`,
      }}
    >
      {photo === null ? null : (
        <img
          src={photo}
          alt=""
          width={504}
          height={630}
          style={{ width: 504, height: 630, objectFit: "cover" }}
        />
      )}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          flex: 1,
          padding: 64,
        }}
      >
        <div
          style={{ display: "flex", fontSize: 28, letterSpacing: 6, textTransform: "uppercase" }}
        >
          {env.BRAND_NAME}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div
            style={{
              display: "flex",
              fontSize: 26,
              color: palette.graphite,
              textTransform: "uppercase",
              letterSpacing: 4,
            }}
          >
            {page.category.name}
          </div>
          <div
            style={{
              display: "flex",
              fontSize: 72,
              fontWeight: 800,
              lineHeight: 1,
              textTransform: "uppercase",
            }}
          >
            {page.name}
          </div>
          <div style={{ display: "flex", fontSize: 36 }}>
            {prices.length > 1 && Math.max(...prices) !== low ? `From ${price}` : price}
          </div>
        </div>
      </div>
    </div>,
    size,
  );
}
