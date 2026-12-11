import { Checkbox, Input, Select, Textarea } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";

import { ActionForm, type FormAction } from "./action-form.tsx";

export interface SeoImage {
  readonly id: string;
  readonly label: string;
  readonly url: string;
}

export interface SeoFieldsProps {
  readonly seo: Schemas["SeoOut"];
  readonly csrf: string;
  /** Null when the admin may view but not edit SEO (no `seo:manage`). */
  readonly action: FormAction | null;
  /** Images that may be the sharing image (a product's own gallery). */
  readonly images: readonly SeoImage[];
}

export function SeoFields({ seo, csrf, action, images }: SeoFieldsProps): ReactNode {
  if (action === null) {
    return (
      <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-[max-content_1fr]">
        <dt className="text-fg-muted">Title</dt>
        <dd>{seo.meta_title ?? "Default"}</dd>
        <dt className="text-fg-muted">Description</dt>
        <dd>{seo.meta_description ?? "Default"}</dd>
        <dt className="text-fg-muted">Search engines</dt>
        <dd>{seo.noindex ? "Hidden (noindex)" : "Indexed"}</dd>
      </dl>
    );
  }
  const current = images.find((image) => image.url === seo.og_image_url);
  return (
    <ActionForm action={action} csrf={csrf} submitLabel="Save SEO">
      <Input
        label="Title"
        name="meta_title"
        maxLength={120}
        hint="Up to 120 characters; about 60 show in search results."
        defaultValue={seo.meta_title ?? ""}
      />
      <Textarea
        label="Description"
        name="meta_description"
        rows={3}
        maxLength={320}
        hint="Up to 320 characters; about 155 show in search results."
        defaultValue={seo.meta_description ?? ""}
      />
      <Input
        label="Canonical URL"
        name="canonical_url"
        maxLength={2048}
        hint="Only when this page duplicates another: a path like /scarves/carre, or an https:// address."
        defaultValue={seo.canonical_url ?? ""}
      />
      {images.length === 0 ? null : (
        <Select
          label="Sharing image"
          name="og_image_media_id"
          placeholder="Default (first image)"
          options={images.map((image) => ({ value: image.id, label: image.label }))}
          defaultValue={current?.id ?? ""}
        />
      )}
      <Checkbox
        label="Hide from search engines (noindex)"
        name="noindex"
        defaultChecked={seo.noindex}
      />
    </ActionForm>
  );
}
