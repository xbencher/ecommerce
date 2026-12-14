import { Badge, buttonClassName, formatMoney, isCurrencyCode, type CurrencyCode } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { csrfToken } from "@repo/auth";
import { Suspense, type ReactNode } from "react";

import { Breadcrumbs } from "@/components/breadcrumbs";
import { JsonLd } from "@/components/json-ld";
import { ProductGrid } from "@/components/product-grid";
import { ProductReviews } from "@/components/product-reviews";
import { RichText } from "@/components/rich-text";
import { WishlistButton } from "@/components/wishlist-button";
import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { getProductPage, getRedirect, type ProductPage } from "@/lib/catalog";
import { getCustomizer } from "@/lib/customization";
import { FREE_DELIVERY_OVER_MINOR } from "@/lib/delivery";
import { localPath, onSite, storefrontHref } from "@/lib/routes";
import { categoryCrumbs, plainText, productLd, truncate, withSeo } from "@/lib/seo";

import { AddToBag, type BagChoice } from "./add-to-bag.tsx";

interface ProductProps {
  readonly params: Promise<{ category: string; product: string }>;
}

const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
/** Not a valid slug, so it never names a product (see generateStaticParams). */
const PLACEHOLDER = "_";

/**
 * Builds never call the API: one placeholder entry gives the route its static shell, and each
 * real product page is rendered on its first request, then served from the cache until its
 * `product:<id>` tag is revalidated (ADR 0012).
 */
export function generateStaticParams(): { category: string; product: string }[] {
  return [{ category: PLACEHOLDER, product: PLACEHOLDER }];
}

async function load(props: ProductProps): Promise<ProductPage> {
  const { category, product } = await props.params;
  if (!SLUG.test(category) || !SLUG.test(product)) notFound();
  const path = `/${category}/${product}`;
  const page = await getProductPage(category, product);
  if (page === null) {
    const target = localPath((await getRedirect(path)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, target));
  }
  if (page.path !== path) permanentRedirect(onSite(env.SITE_URL, page.path));
  return page;
}

export async function generateMetadata(props: ProductProps): Promise<Metadata> {
  const page = await load(props);
  const summary = plainText(page.description);
  return withSeo(page.seo, {
    title: page.subtitle === null ? page.name : `${page.name} — ${page.subtitle}`,
    description: truncate(
      summary === "" ? `${page.name} by ${env.BRAND_NAME}, in ${page.category.name}.` : summary,
    ),
    path: page.path,
  });
}

function money(amountMinor: number, currency: CurrencyCode): string {
  return formatMoney({ amountMinor, currency });
}

/** The option values the variants come in, grouped by attribute, in first-seen order. */
function optionGroups(page: ProductPage): {
  code: string;
  name: string;
  values: { label: string; hex: string | null }[];
}[] {
  const groups = new Map<
    string,
    { name: string; values: Map<string, { label: string; hex: string | null }> }
  >();
  for (const variant of page.variants) {
    for (const option of variant.options) {
      const group = groups.get(option.attribute_code) ?? {
        name: option.attribute_name,
        values: new Map<string, { label: string; hex: string | null }>(),
      };
      group.values.set(option.value_code, { label: option.label, hex: option.hex_color });
      groups.set(option.attribute_code, group);
    }
  }
  return [...groups].map(([code, group]) => ({
    code,
    name: group.name,
    values: [...group.values.values()],
  }));
}

function Gallery({ page }: { readonly page: ProductPage }): ReactNode {
  const [first, ...rest] = page.images;
  if (first === undefined) {
    return <div aria-hidden="true" className="aspect-[4/5] w-full bg-surface-raised" />;
  }
  return (
    <div className="flex flex-col gap-4">
      {/* The LCP element: the only image preloaded on the page. */}
      <Image
        src={first.url}
        alt={first.alt}
        width={first.width}
        height={first.height}
        sizes="(min-width: 1024px) 55vw, 100vw"
        preload
        fetchPriority="high"
        className="ui-pop-in aspect-[4/5] w-full rounded-3xl bg-surface-raised object-cover"
      />
      {rest.length === 0 ? null : (
        <ul aria-label="More images" data-reveal-stagger className="grid grid-cols-2 gap-4">
          {rest.map((image) => (
            <li key={image.url} data-reveal="pop">
              <Image
                src={image.url}
                alt={image.alt}
                width={image.width}
                height={image.height}
                sizes="(min-width: 1024px) 27vw, 50vw"
                className="aspect-[4/5] w-full rounded-3xl bg-surface-raised object-cover"
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Section({
  title,
  children,
}: {
  readonly title: string;
  readonly children: ReactNode;
}): ReactNode {
  return (
    <details className="group border-t border-border">
      <summary className="label-caps flex min-h-14 cursor-pointer items-center justify-between">
        {title}
        <span aria-hidden="true" className="group-open:rotate-45 motion-safe:transition-transform">
          +
        </span>
      </summary>
      <div className="pb-6">{children}</div>
    </details>
  );
}

/** The per-visitor part of the buy box (its CSRF token), streamed into the cached page. */
async function BuyBox({ choices }: { readonly choices: readonly BagChoice[] }): Promise<ReactNode> {
  const csrf = await csrfToken(authConfig);
  return <AddToBag choices={choices} csrf={csrf} />;
}

function bagChoices(page: ProductPage): BagChoice[] {
  return page.variants.map((variant) => ({
    id: variant.id,
    label:
      variant.options.length === 0
        ? variant.sku
        : variant.options.map((option) => option.label).join(" · "),
  }));
}

export default async function ProductRoute(props: ProductProps): Promise<ReactNode> {
  const page = await load(props);
  const { category, product } = await props.params;
  // Cached and tagged with the product: the button appears once the atelier enables it.
  const customizable =
    page.is_customizable && (await getCustomizer(page.id, category, product)) !== null;
  const currency: CurrencyCode = isCurrencyCode(page.currency) ? page.currency : "INR";
  const prices = page.variants.map((variant) => variant.price_minor);
  const low = prices.length === 0 ? page.price_minor : Math.min(...prices);
  const high = prices.length === 0 ? page.price_minor : Math.max(...prices);
  const compareAt = page.compare_at_price_minor ?? null;
  const wasPrice = low === high && compareAt !== null && compareAt > low ? compareAt : null;
  const groups = optionGroups(page);
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-16 px-6 pt-6 pb-10 sm:pb-14">
      <Breadcrumbs
        crumbs={[...categoryCrumbs(page.breadcrumbs), { name: page.name, path: page.path }]}
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:gap-16">
        <Gallery page={page} />
        <div className="flex flex-col gap-8 lg:sticky lg:top-8 lg:self-start">
          <header className="flex flex-col gap-3">
            {page.subtitle === null ? null : (
              <p className="label-caps text-fg-muted">{page.subtitle}</p>
            )}
            <h1 className="text-4xl sm:text-5xl">{page.name}</h1>
            <p className="flex items-baseline gap-3 text-xl">
              {low === high ? (
                <span>{money(low, currency)}</span>
              ) : (
                <span>
                  {money(low, currency)} – {money(high, currency)}
                </span>
              )}
              {wasPrice === null ? null : (
                <>
                  <s className="text-base text-fg-muted">
                    <span className="sr-only">Was </span>
                    {money(wasPrice, currency)}
                  </s>
                  <Badge tone="sale">Sale</Badge>
                </>
              )}
            </p>
            <p className="text-sm text-fg-muted">Inclusive of all taxes.</p>
            <p className="inline-flex items-center gap-2 self-start rounded-full bg-primary/15 px-3 py-1 text-sm text-fg">
              <span aria-hidden="true" className="text-primary">
                ✦
              </span>
              {low >= FREE_DELIVERY_OVER_MINOR
                ? "Free delivery on this piece"
                : `Free delivery on orders over ${money(FREE_DELIVERY_OVER_MINOR, currency)}`}
            </p>
            {page.rating === null ? null : (
              <a href="#reviews" className="text-sm">
                {page.rating.average.toFixed(1)} out of 5 · {page.rating.count}{" "}
                {page.rating.count === 1 ? "review" : "reviews"}
              </a>
            )}
          </header>
          {groups.length === 0 ? null : (
            <dl className="flex flex-col gap-4">
              {groups.map((group) => (
                <div key={group.code} className="flex flex-col gap-2">
                  <dt className="label-caps text-fg-muted">{group.name}</dt>
                  <dd>
                    <ul className="flex flex-wrap gap-2">
                      {group.values.map((value) => (
                        <li
                          key={value.label}
                          className="inline-flex min-h-11 items-center gap-2 border border-border px-4 text-sm"
                        >
                          {value.hex === null ? null : (
                            <span
                              aria-hidden="true"
                              className="size-4 rounded-full border border-border"
                              style={{ backgroundColor: value.hex }}
                            />
                          )}
                          {value.label}
                        </li>
                      ))}
                    </ul>
                  </dd>
                </div>
              ))}
            </dl>
          )}
          <ul className="flex flex-col gap-2 text-sm">
            <li>
              {page.is_ready_stock
                ? "Ready to ship."
                : `Made to order: ready to ship in about ${String(page.lead_time_days)} days.`}
            </li>
            {page.is_customizable ? <li>Can be personalised by our atelier.</li> : null}
          </ul>
          {page.is_ready_stock && page.variants.length > 0 ? (
            <Suspense fallback={<AddToBag choices={bagChoices(page)} csrf={null} />}>
              <BuyBox choices={bagChoices(page)} />
            </Suspense>
          ) : null}
          {customizable ? (
            <Link
              href={storefrontHref(`${page.path}/customize`)}
              className={buttonClassName({ variant: "primary", size: "lg" })}
            >
              Personalise this piece
            </Link>
          ) : null}
          <WishlistButton productId={page.id} path={page.path} />
          <div>
            {page.description.length === 0 ? null : (
              <section aria-labelledby="description" className="flex flex-col gap-4 pb-8">
                <h2 id="description" className="sr-only">
                  Description
                </h2>
                <RichText nodes={page.description} />
              </section>
            )}
            {page.attributes.length === 0 ? null : (
              <Section title="Details">
                <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
                  {page.attributes.map((attribute) => (
                    <div key={attribute.code} className="contents">
                      <dt className="text-fg-muted">{attribute.name}</dt>
                      <dd>{attribute.values.join(", ")}</dd>
                    </div>
                  ))}
                </dl>
              </Section>
            )}
            {page.care.length === 0 ? null : (
              <Section title="Care">
                <RichText nodes={page.care} />
              </Section>
            )}
            {page.size_guide.length === 0 ? null : (
              <Section title="Size guide">
                <RichText nodes={page.size_guide} />
              </Section>
            )}
          </div>
        </div>
      </div>
      <ProductReviews productId={page.id} />
      {page.related.length === 0 ? null : (
        <section aria-labelledby="related" className="flex flex-col gap-8">
          <h2 id="related" className="text-3xl">
            You may also like
          </h2>
          <ProductGrid products={page.related} label="You may also like" />
        </section>
      )}
      <JsonLd data={productLd(env.SITE_URL, env.BRAND_NAME, page)} />
    </main>
  );
}
