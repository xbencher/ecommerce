import { Checkbox, Input, Select, Textarea } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";
import { indiaTimeField } from "@/lib/form-values";

import { PLACEMENTS, PLACEMENT_KEYS } from "./placements.ts";

export function BannerFields({ banner }: { readonly banner?: Schemas["BannerOut"] }): ReactNode {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <Select
          label="Where it shows"
          name="placement"
          options={PLACEMENT_KEYS.map((key) => ({ value: key, label: PLACEMENTS[key] }))}
          defaultValue={banner?.placement ?? "home_hero"}
          required
        />
        <Select
          label="Theme"
          name="theme"
          options={[
            { value: "ivory", label: "Ivory (light)" },
            { value: "noir", label: "Noir (dark)" },
          ]}
          defaultValue={banner?.theme ?? "ivory"}
        />
      </div>
      <Input
        label="Title"
        name="title"
        maxLength={160}
        defaultValue={banner?.title ?? ""}
        required
      />
      <Textarea
        label="Subtitle"
        name="subtitle"
        rows={2}
        maxLength={300}
        defaultValue={banner?.subtitle ?? ""}
      />
      <div className="grid gap-4 md:grid-cols-2">
        <Input
          label="Button label"
          name="cta_label"
          maxLength={40}
          hint="Optional; needs a link too."
          defaultValue={banner?.cta_label ?? ""}
        />
        <Input
          label="Button link"
          name="cta_url"
          maxLength={2048}
          hint="A site path like /stoles, or an https:// address."
          defaultValue={banner?.cta_url ?? ""}
        />
        <Input
          label="Starts (India time)"
          name="starts_at"
          type="datetime-local"
          hint="Empty: shows straight away."
          defaultValue={indiaTimeField(banner?.starts_at)}
        />
        <Input
          label="Ends (India time)"
          name="ends_at"
          type="datetime-local"
          hint="Empty: shows until switched off."
          defaultValue={indiaTimeField(banner?.ends_at)}
        />
      </div>
      <Checkbox label="Active" name="is_active" defaultChecked={banner?.is_active ?? true} />
    </>
  );
}
