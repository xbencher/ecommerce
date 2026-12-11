import "server-only";

import { z } from "zod";

import { checked, optional } from "@/lib/mutation";

export const SEO_INVALID =
  "Check the SEO fields: titles up to 120 characters, descriptions up to 320, and a canonical " +
  "URL that is a site path (/…) or an https:// address.";

export const seoSchema = z.object({
  meta_title: z.string().max(120).nullable(),
  meta_description: z.string().max(320).nullable(),
  canonical_url: z
    .string()
    .regex(/^(\/[^/\s][^\s]*|\/|https:\/\/[^\s]+)$/)
    .max(2048)
    .nullable(),
  noindex: z.boolean(),
  og_image_media_id: z.uuid().nullable(),
});

export type SeoInput = z.infer<typeof seoSchema>;

export function seoInput(form: FormData): SeoInput {
  return {
    meta_title: optional(form, "meta_title"),
    meta_description: optional(form, "meta_description"),
    canonical_url: optional(form, "canonical_url"),
    noindex: checked(form, "noindex"),
    og_image_media_id: optional(form, "og_image_media_id"),
  };
}
