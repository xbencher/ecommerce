import { csrfToken } from "@repo/auth";
import { Badge, Input, Select } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import { adminApi, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { addSection, removeSection, reorderSections, toggleSection } from "../actions.ts";

export const metadata: Metadata = { title: "Homepage" };

type Kind = Schemas["SectionOut"]["kind"];

const KINDS: Record<Kind, string> = {
  hero: "Hero banner",
  categories: "Category tiles",
  featured_collection: "Featured collection",
  editorial: "Editorial block",
  new_arrivals: "New arrivals",
};

export default async function HomepageEditor(): Promise<ReactNode> {
  await requirePermission("homepage:manage");
  const api = await adminApi();
  const [layout, banners, collections] = await Promise.all([
    must(api.GET("/admin/marketing/homepage")),
    api.GET("/admin/marketing/banners").then((r) => r.data ?? []),
    api.GET("/admin/marketing/collections").then((r) => r.data ?? []),
  ]);
  const csrf = await csrfToken(authConfig);
  const bannerName = new Map(banners.map((b) => [b.id, b.title]));
  const collectionName = new Map(collections.map((c) => [c.id, c.title]));
  // Every change sends back the arrangement as loaded, so a concurrent save is refused.
  const loaded = {
    layout: JSON.stringify({ sections: layout.sections }),
    version: layout.version ?? "",
  };

  function describe(section: Schemas["SectionOut"]): string {
    const bannerId = section.banner_id ?? null;
    const collectionId = section.collection_id ?? null;
    if (bannerId !== null) return bannerName.get(bannerId) ?? "Missing banner";
    if (collectionId !== null) return collectionName.get(collectionId) ?? "Missing collection";
    return section.heading ?? "";
  }

  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Homepage"
        description="Sections show top to bottom. With none, the storefront shows its default layout: categories, then new arrivals."
      />
      <Section id="sections" title="Sections">
        {layout.sections.length === 0 ? (
          <EmptyState title="Default layout" />
        ) : (
          <SortableList
            label="Homepage sections"
            action={reorderSections}
            csrf={csrf}
            hiddenFields={loaded}
            items={layout.sections.map((section) => ({
              id: section.id,
              label: KINDS[section.kind],
              content: (
                <span className="flex flex-wrap items-center justify-between gap-4">
                  <span className="flex flex-col">
                    <span>
                      {KINDS[section.kind]} {section.is_active ? null : <Badge>Hidden</Badge>}
                    </span>
                    <span className="text-sm text-fg-muted">{describe(section)}</span>
                  </span>
                  <span className="flex gap-2">
                    <ActionForm
                      action={toggleSection}
                      csrf={csrf}
                      submitLabel={section.is_active ? "Hide" : "Show"}
                      variant="ghost"
                    >
                      <input type="hidden" name="section_id" value={section.id} />
                      <input type="hidden" name="layout" value={loaded.layout} />
                      <input type="hidden" name="version" value={loaded.version} />
                    </ActionForm>
                    <ActionForm
                      action={removeSection}
                      csrf={csrf}
                      submitLabel="Remove"
                      variant="ghost"
                    >
                      <input type="hidden" name="section_id" value={section.id} />
                      <input type="hidden" name="layout" value={loaded.layout} />
                      <input type="hidden" name="version" value={loaded.version} />
                    </ActionForm>
                  </span>
                </span>
              ),
            }))}
          />
        )}
      </Section>
      <Section
        id="add"
        title="Add a section"
        description="A hero needs a homepage-hero banner, an editorial block an editorial banner, and a featured collection a collection. Others need neither."
      >
        <ActionForm
          action={addSection}
          csrf={csrf}
          submitLabel="Add section"
          className="grid gap-4 md:grid-cols-2"
        >
          <input type="hidden" name="layout" value={loaded.layout} />
          <input type="hidden" name="version" value={loaded.version} />
          <Select
            label="Kind"
            name="kind"
            options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))}
            required
          />
          <Input label="Heading" name="heading" maxLength={120} hint="Optional." />
          <Select
            label="Banner"
            name="banner_id"
            placeholder="None"
            options={banners
              .filter((b) => b.placement === "home_hero" || b.placement === "editorial")
              .map((b) => ({
                value: b.id,
                label: `${b.title} (${b.placement === "home_hero" ? "hero" : "editorial"})`,
              }))}
          />
          <Select
            label="Collection"
            name="collection_id"
            placeholder="None"
            options={collections.map((c) => ({ value: c.id, label: c.title }))}
          />
        </ActionForm>
      </Section>
    </main>
  );
}
