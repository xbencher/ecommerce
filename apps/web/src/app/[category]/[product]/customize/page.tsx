import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { Breadcrumbs } from "@/components/breadcrumbs";
import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { getProductPage, getRedirect } from "@/lib/catalog";
import { currentOwner, getCustomizer, ownerApi } from "@/lib/customization";
import type { Customizer as CustomizerData } from "@/lib/design";
import { LETTERING_CLASSES, LETTERING_FONTS } from "@/lib/lettering-fonts";
import { localPath, onSite } from "@/lib/routes";
import { categoryCrumbs, withSeo } from "@/lib/seo";

import { Customizer } from "./customizer.tsx";
import { SessionFeed, SessionProvider, type SavedDesign } from "./session.tsx";

interface Props {
  readonly params: Promise<{ category: string; product: string }>;
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const PLACEHOLDER = "_";
/** The customizer has no SEO overrides of its own: titles and canonical come from the product. */
const NO_SEO = {
  canonical_url: null,
  meta_description: null,
  meta_title: null,
  noindex: false,
  og_image_url: null,
};

/** As for product pages: builds never call the API; each customizer renders on first request. */
export function generateStaticParams(): { category: string; product: string }[] {
  return [{ category: PLACEHOLDER, product: PLACEHOLDER }];
}

interface Loaded {
  readonly customizer: CustomizerData;
  readonly crumbs: { name: string; path: string }[];
}

async function load(props: Props): Promise<Loaded> {
  const { category, product } = await props.params;
  if (!SLUG.test(category) || !SLUG.test(product)) notFound();
  const path = `/${category}/${product}`;
  const page = await getProductPage(category, product);
  if (page === null) {
    const target = localPath((await getRedirect(path)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, `${target}/customize`));
  }
  if (page.path !== path) permanentRedirect(onSite(env.SITE_URL, `${page.path}/customize`));
  const customizer = await getCustomizer(page.id, category, product);
  if (customizer === null) notFound();
  return {
    customizer,
    crumbs: [
      ...categoryCrumbs(page.breadcrumbs),
      { name: page.name, path: page.path },
      { name: "Personalise", path: `${page.path}/customize` },
    ],
  };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { customizer } = await load(props);
  return withSeo(NO_SEO, {
    title: `Personalise ${customizer.name}`,
    description: `Design your own ${customizer.name}: choose colours and materials, add a monogram or your artwork, and see the price and delivery date as you go.`,
    path: `${customizer.path}/customize`,
  });
}

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

/** The per-visitor part: streamed, never cached. */
async function Session({
  searchParams,
}: {
  readonly searchParams: Props["searchParams"];
}): Promise<ReactNode> {
  const csrf = await csrfToken(authConfig);
  const owner = await currentOwner(false);
  const designId = first((await searchParams)["design"]);
  let saved: SavedDesign | null = null;
  if (owner !== null && UUID.test(designId)) {
    const result = await ownerApi(owner).GET("/customization/designs/{design_id}", {
      params: { path: { design_id: designId } },
    });
    const design = result.data;
    if (design !== undefined) {
      saved = {
        id: design.id,
        name: design.name,
        variantId: design.variant_id,
        spec: design.spec,
        images: design.images,
        shareToken: design.share_token,
      };
    }
  }
  return <SessionFeed csrf={csrf} signedIn={owner?.signedIn ?? false} saved={saved} />;
}

export default async function CustomizePage(props: Props): Promise<ReactNode> {
  const { customizer, crumbs } = await load(props);
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <Breadcrumbs crumbs={crumbs} />
      <header className="flex flex-col gap-3">
        <p className="label-caps text-fg-muted">Personalise</p>
        <h1 className="text-4xl sm:text-5xl">{customizer.name}</h1>
      </header>
      <SessionProvider>
        <Customizer
          data={customizer}
          fonts={LETTERING_FONTS}
          fontClasses={LETTERING_CLASSES}
          loginHref={`${customizer.path}/customize`}
        />
        <Suspense fallback={null}>
          <Session searchParams={props.searchParams} />
        </Suspense>
      </SessionProvider>
    </main>
  );
}
