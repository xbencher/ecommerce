import { Checkbox, Input, Textarea } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";

export function CollectionFields({
  collection,
}: {
  readonly collection?: Schemas["CollectionOut"];
}): ReactNode {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <Input
          label="Title"
          name="title"
          maxLength={120}
          defaultValue={collection?.title ?? ""}
          required
        />
        <Input
          label="URL slug"
          name="slug"
          maxLength={120}
          hint="Shown at /collections/<slug>, e.g. wedding-edit."
          defaultValue={collection?.slug ?? ""}
          required
        />
      </div>
      <Textarea
        label="Description"
        name="description"
        rows={3}
        maxLength={1000}
        defaultValue={collection?.description ?? ""}
      />
      <Checkbox
        label="Published (visible on the storefront)"
        name="published"
        defaultChecked={collection?.status === "published"}
      />
    </>
  );
}
