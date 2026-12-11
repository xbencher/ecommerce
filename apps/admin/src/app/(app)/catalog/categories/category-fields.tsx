import { Checkbox, Input, Select, Textarea, type SelectOption } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";

export interface CategoryFieldsProps {
  readonly parents: readonly SelectOption[];
  readonly category?: Schemas["CategoryOut"];
}

/** Shared by the create and edit forms. */
export function CategoryFields({ parents, category }: CategoryFieldsProps): ReactNode {
  return (
    <div className="grid gap-5 md:grid-cols-2">
      <Input label="Name" name="name" required maxLength={120} defaultValue={category?.name} />
      <Input
        label="URL slug"
        name="slug"
        required
        maxLength={120}
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        hint="Lowercase words joined by hyphens, e.g. silk-scarves. Changing it on a live category adds a redirect."
        defaultValue={category?.slug}
      />
      <Select
        label="Parent"
        name="parent_id"
        options={parents}
        placeholder="None (top level)"
        defaultValue={category?.parent_id ?? ""}
      />
      <Checkbox
        label="Visible on the storefront"
        name="is_active"
        defaultChecked={category?.is_active ?? true}
        hint="Hiding a category also hides everything under it."
      />
      <Textarea
        label="Description"
        name="description"
        rows={4}
        maxLength={2000}
        className="md:col-span-2"
        defaultValue={category?.description}
      />
    </div>
  );
}
