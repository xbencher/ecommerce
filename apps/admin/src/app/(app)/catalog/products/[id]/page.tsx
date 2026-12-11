import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { SeoFields } from "@/components/seo-fields";
import { adminApi, can, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { flattenTree } from "@/lib/category-tree";

import { deleteProduct, setProductSeo } from "../actions.ts";
import { customizationPage, STATUS_LABELS } from "../routes.ts";
import {
  AttributesSection,
  DetailsSection,
  MediaSection,
  RelatedSection,
  StatusSection,
  VariantsSection,
  type Rights,
} from "./sections.tsx";

interface Props {
  readonly params: Promise<{ id: string }>;
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

async function load(id: string): Promise<Schemas["ProductDetail"]> {
  const api = await adminApi();
  return must(
    api.GET("/admin/catalog/products/{product_id}", { params: { path: { product_id: id } } }),
  );
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `${(await load((await params).id)).name} · Products` };
}

const SECTIONS = [
  ["status", "Status"],
  ["details", "Details"],
  ["media", "Images"],
  ["variants", "Variants"],
  ["attributes", "Attributes"],
  ["related", "Related"],
  ["seo", "SEO"],
] satisfies [string, string][];

export default async function ProductPage({ params, searchParams }: Props): Promise<ReactNode> {
  const { id } = await params;
  const profile = await requirePermission("products:read");
  const raw = (await searchParams)["related"];
  const search = (Array.isArray(raw) ? raw[0] : raw)?.trim().slice(0, 100) ?? "";
  const api = await adminApi();
  const product = await load(id);
  const [problems, categories, links, attributes, candidates, csrf] = await Promise.all([
    must(
      api.GET("/admin/catalog/products/{product_id}/readiness", {
        params: { path: { product_id: id } },
      }),
    ),
    must(api.GET("/admin/catalog/categories")),
    must(
      api.GET("/admin/catalog/categories/{category_id}/attributes", {
        params: { path: { category_id: product.category_id } },
      }),
    ),
    must(api.GET("/admin/catalog/attributes")),
    search === ""
      ? Promise.resolve([])
      : must(
          api.GET("/admin/catalog/products", {
            params: { query: { q: search, page: 1, page_size: 20 } },
          }),
        ).then((page) => page.items),
    csrfToken(authConfig),
  ]);

  const rights: Rights = {
    update: can(profile, "products:update"),
    pricing: can(profile, "pricing:update"),
    publish: can(profile, "products:publish"),
    upload: can(profile, "media:upload"),
    removeMedia: can(profile, "media:delete"),
  };
  const valuesOf = new Map(attributes.map((attribute) => [attribute.id, attribute.values]));
  const axes = links
    .filter((link) => link.is_variant_axis)
    .map((link) => ({ attribute: link, values: valuesOf.get(link.attribute_id) ?? [] }));
  const common = { product, csrf, rights };

  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title={product.name}
        description={product.path}
        back={<Link href="/catalog/products">← All products</Link>}
        actions={
          <Badge tone={product.status === "published" ? "accent" : "neutral"}>
            {STATUS_LABELS[product.status] ?? product.status}
          </Badge>
        }
      />

      <nav
        aria-label="Sections of this product"
        className="flex flex-wrap gap-x-6 gap-y-2 border-y border-border py-3"
      >
        {SECTIONS.map(([anchor, label]) => (
          <a key={anchor} href={`#${anchor}`} className="min-h-11 content-center">
            {label}
          </a>
        ))}
        {product.is_customizable && can(profile, "customization:read") ? (
          <Link href={customizationPage(product.id)} className="min-h-11 content-center">
            Customisation →
          </Link>
        ) : null}
      </nav>

      <StatusSection {...common} problems={problems} />
      <DetailsSection
        {...common}
        categories={flattenTree(categories).map(({ item, trail }) => ({
          value: item.id,
          label: trail,
        }))}
      />
      <MediaSection {...common} />
      <VariantsSection {...common} axes={axes} />
      <AttributesSection
        {...common}
        links={links.filter((link) => !link.is_variant_axis)}
        valuesOf={valuesOf}
      />
      <RelatedSection {...common} search={search} candidates={candidates} />

      <Section
        id="seo"
        title="SEO"
        description="Leave empty to use the product name, description and cover image."
      >
        <SeoFields
          seo={product.seo}
          csrf={csrf}
          action={can(profile, "seo:manage") ? setProductSeo.bind(null, product.id) : null}
          images={product.media.map((media, index) => ({
            id: media.id,
            label: `${String(index + 1)}. ${media.alt_text}`,
            url: media.url,
          }))}
        />
      </Section>

      {can(profile, "products:delete") ? (
        <Section
          id="delete"
          title="Delete product"
          description="It disappears from the storefront and its address redirects to the category. Orders keep their records."
        >
          <ActionForm
            action={deleteProduct.bind(null, product.id)}
            csrf={csrf}
            submitLabel="Delete product"
            variant="secondary"
            confirm={`Delete ${product.name}?`}
          />
        </Section>
      ) : null}
    </main>
  );
}
