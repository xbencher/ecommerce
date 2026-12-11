"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { toPaise } from "@/lib/money-input";
import { all, checked, mutate, optional, text } from "@/lib/mutation";
import { seoInput, seoSchema, SEO_INVALID } from "@/lib/seo-form";

import { IST_OFFSET, PRODUCTS, productPage } from "./routes.ts";

const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const slug = z
  .string()
  .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
  .max(160);
const name = z.string().min(1).max(200);
const markdown = z.string().max(20_000);
const paise = z.int().min(0).max(100_000_000_00);
const sku = z.string().regex(/^[A-Z0-9][A-Z0-9-]{1,63}$/);
const alt = z.string().min(1).max(300);

/** A rupee field: absent when the admin cannot see prices, null when left empty. */
function money(form: FormData, field: string): number | null | undefined {
  if (!form.has(field)) return undefined;
  const value = text(form, field);
  if (value === "") return null;
  return toPaise(value) ?? Number.NaN;
}

function whole(form: FormData, field: string): number {
  const value = text(form, field);
  return /^\d{1,9}$/.test(value) ? Number(value) : Number.NaN;
}

function gstBps(form: FormData): number {
  const value = text(form, "gst_percent");
  return /^\d{1,2}(\.\d{1,2})?$/.test(value) ? Math.round(Number(value) * 100) : Number.NaN;
}

// ---------------------------------------------------------------- products

const createSchema = z.object({
  category_id: uuid,
  name,
  slug,
  base_price_minor: paise,
  is_ready_stock: z.boolean(),
  is_customizable: z.boolean(),
  // Filled in on the editor afterwards.
  subtitle: z.null(),
  description: z.literal(""),
  care_instructions: z.literal(""),
  size_guide: z.literal(""),
  compare_at_price_minor: z.null(),
  lead_time_days: z.literal(0),
  hsn_code: z.null(),
  gst_rate_bps: z.literal(0),
});

export async function createProduct(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: createSchema,
    read: (f) => ({
      category_id: text(f, "category_id"),
      name: text(f, "name"),
      slug: text(f, "slug"),
      base_price_minor: money(f, "base_price"),
      is_ready_stock: checked(f, "is_ready_stock"),
      is_customizable: checked(f, "is_customizable"),
      subtitle: null,
      description: "",
      care_instructions: "",
      size_guide: "",
      compare_at_price_minor: null,
      lead_time_days: 0,
      hsn_code: null,
      gst_rate_bps: 0,
    }),
    invalid:
      "Check the category, name, URL slug (lowercase letters, numbers and hyphens) and price in rupees.",
    call: (api, body) => api.POST("/admin/catalog/products", { body }),
    revalidate: [PRODUCTS],
    next: (product) => productPage(product.id),
  });
}

const detailsSchema = z.object({
  expected_updated_at: version,
  category_id: uuid,
  name,
  slug,
  subtitle: z.string().max(200).nullable(),
  description: markdown,
  care_instructions: markdown,
  size_guide: markdown,
  base_price_minor: paise.exactOptional(),
  compare_at_price_minor: paise.nullable().exactOptional(),
  is_ready_stock: z.boolean(),
  is_customizable: z.boolean(),
  lead_time_days: z.int().min(0).max(365),
  hsn_code: z
    .string()
    .regex(/^[0-9]{4,8}$/)
    .nullable(),
  gst_rate_bps: z.int().min(0).max(10_000),
});

function details(form: FormData): Record<string, unknown> {
  const fields: Record<string, unknown> = {
    expected_updated_at: text(form, "expected_updated_at"),
    category_id: text(form, "category_id"),
    name: text(form, "name"),
    slug: text(form, "slug"),
    subtitle: optional(form, "subtitle"),
    description: text(form, "description"),
    care_instructions: text(form, "care_instructions"),
    size_guide: text(form, "size_guide"),
    is_ready_stock: checked(form, "is_ready_stock"),
    is_customizable: checked(form, "is_customizable"),
    lead_time_days: whole(form, "lead_time_days"),
    hsn_code: optional(form, "hsn_code"),
    gst_rate_bps: gstBps(form),
  };
  // Prices are only sent by admins who may change them (the inputs are not rendered otherwise).
  const price = money(form, "base_price");
  if (price !== undefined) fields["base_price_minor"] = price;
  const compareAt = money(form, "compare_at_price");
  if (compareAt !== undefined) fields["compare_at_price_minor"] = compareAt;
  return fields;
}

export async function updateProduct(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: detailsSchema,
    read: details,
    invalid:
      "Check the highlighted rules: name and slug, prices in rupees, lead time 0–365 days, " +
      "an HSN code of 4–8 digits and a GST rate in percent.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/products/{product_id}", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [PRODUCTS, productPage(id)],
  });
}

export async function setStatus(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      status: z.enum(["draft", "scheduled", "published", "archived"]),
      publish_at: version.nullable(),
    }),
    read: (f) => {
      const status = text(f, "status");
      const at = text(f, "publish_at");
      return {
        expected_updated_at: text(f, "expected_updated_at"),
        status,
        // datetime-local has no zone; the admin enters India Standard Time.
        publish_at: status === "scheduled" ? (at === "" ? "" : `${at}:00${IST_OFFSET}`) : null,
      };
    },
    invalid: "Choose a status, and a date and time to publish a scheduled product.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/status", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [PRODUCTS, productPage(id)],
    notice: "Status saved.",
  });
}

export async function deleteProduct(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/products/{product_id}", {
        params: { path: { product_id: id } },
      }),
    revalidate: [PRODUCTS],
    redirectTo: PRODUCTS,
  });
}

// ---------------------------------------------------------------- attributes and related

export async function setAttributes(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      attributes: z
        .array(
          z.object({
            attribute_id: uuid,
            value_ids: z.array(uuid).max(50),
            text: z.string().max(500).nullable(),
            number: z.number().min(-1e9).max(1e9).nullable(),
            boolean: z.boolean().nullable(),
          }),
        )
        .max(100),
    }),
    read: (f) => ({
      attributes: all(f, "attribute")
        .map((attributeId) => {
          const kind = text(f, `kind:${attributeId}`);
          const raw = text(f, `value:${attributeId}`);
          return {
            attribute_id: attributeId,
            value_ids:
              kind === "multiselect" || kind === "select" || kind === "color"
                ? all(f, `value:${attributeId}`).filter((value) => value !== "")
                : [],
            text: kind === "text" && raw !== "" ? raw : null,
            number: kind === "number" && raw !== "" ? Number(raw) : null,
            boolean: kind === "boolean" && raw !== "" ? raw === "yes" : null,
          };
        })
        // An attribute left empty is not set on the product.
        .filter(
          (given) =>
            given.value_ids.length > 0 ||
            given.text !== null ||
            given.number !== null ||
            given.boolean !== null,
        ),
    }),
    invalid:
      "Check the attribute values: numbers must be plain numbers, text up to 500 characters.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/attributes", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
  });
}

export async function setRelated(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ product_ids: z.array(uuid).max(12) }),
    read: (f) => ({ product_ids: [...new Set(all(f, "product_ids"))] }),
    invalid: "Choose at most 12 related products.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/related", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
  });
}

export async function setProductSeo(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: seoSchema,
    read: seoInput,
    invalid: SEO_INVALID,
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/seo", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
  });
}

// ---------------------------------------------------------------- variants

export async function createVariant(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      sku,
      price_minor: paise.nullable().exactOptional(),
      compare_at_price_minor: paise.nullable().exactOptional(),
      weight_grams: z.int().min(1).max(100_000).nullable(),
      is_active: z.boolean(),
      options: z.array(z.object({ attribute_id: uuid, value_id: uuid })).max(10),
    }),
    read: (f) => {
      const weight = text(f, "weight_grams");
      const fields: Record<string, unknown> = {
        sku: text(f, "sku").toUpperCase(),
        weight_grams: weight === "" ? null : whole(f, "weight_grams"),
        is_active: checked(f, "is_active"),
        options: all(f, "axis").map((attributeId) => ({
          attribute_id: attributeId,
          value_id: text(f, `option:${attributeId}`),
        })),
      };
      const price = money(f, "price");
      if (price !== undefined) fields["price_minor"] = price;
      const compareAt = money(f, "compare_at_price");
      if (compareAt !== undefined) fields["compare_at_price_minor"] = compareAt;
      return fields;
    },
    invalid:
      "Check the variant: an SKU of capital letters, digits and hyphens, prices in rupees, " +
      "weight in whole grams, and a choice for every option.",
    call: (api, body) =>
      api.POST("/admin/catalog/products/{product_id}/variants", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
    notice: "Variant added.",
  });
}

export async function updateVariant(
  id: string,
  variantId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      sku,
      price_minor: paise.nullable().exactOptional(),
      compare_at_price_minor: paise.nullable().exactOptional(),
      weight_grams: z.int().min(1).max(100_000).nullable(),
      is_active: z.boolean(),
    }),
    read: (f) => {
      const weight = text(f, "weight_grams");
      const fields: Record<string, unknown> = {
        expected_updated_at: text(f, "expected_updated_at"),
        sku: text(f, "sku").toUpperCase(),
        weight_grams: weight === "" ? null : whole(f, "weight_grams"),
        is_active: checked(f, "is_active"),
      };
      const price = money(f, "price");
      if (price !== undefined) fields["price_minor"] = price;
      const compareAt = money(f, "compare_at_price");
      if (compareAt !== undefined) fields["compare_at_price_minor"] = compareAt;
      return fields;
    },
    invalid: "Check the SKU, prices in rupees and weight in whole grams.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/products/{product_id}/variants/{variant_id}", {
        params: { path: { product_id: id, variant_id: variantId } },
        body,
      }),
    revalidate: [productPage(id)],
  });
}

export async function deleteVariant(
  id: string,
  variantId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/products/{product_id}/variants/{variant_id}", {
        params: { path: { product_id: id, variant_id: variantId } },
      }),
    revalidate: [productPage(id)],
    notice: "Variant removed.",
  });
}

export async function reorderVariants(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(500) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/variants/order", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
    notice: "Order saved.",
  });
}

// ---------------------------------------------------------------- media

/** Same limits as the API: checked here first so a wrong file is not sent at all. */
const IMAGE_TYPES: ReadonlySet<string> = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;

const uploadSchema = z.object({
  image: z
    .instanceof(File)
    .refine((file) => file.size > 0 && file.size <= MAX_IMAGE_BYTES)
    .refine((file) => IMAGE_TYPES.has(file.type)),
  alt_text: alt,
  variant_id: uuid.nullable(),
});

export async function uploadMedia(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: uploadSchema,
    read: (f) => ({
      image: f.get("image"),
      alt_text: text(f, "alt_text"),
      variant_id: optional(f, "variant_id"),
    }),
    invalid: "Choose a JPEG, PNG or WebP image of up to 15 MB, and describe it in the alt text.",
    call: async (api, { image, alt_text: altText, variant_id: variantId }) => {
      const bytes = new Uint8Array(await image.arrayBuffer());
      return api.POST("/admin/catalog/products/{product_id}/media", {
        params: {
          path: { product_id: id },
          query: { alt_text: altText, variant_id: variantId },
        },
        // The API takes the raw image as the body; the server re-checks type and size.
        body: "",
        bodySerializer: () => bytes,
        headers: { "Content-Type": image.type },
      });
    },
    revalidate: [productPage(id)],
    notice: "Image added.",
  });
}

export async function updateMedia(
  id: string,
  mediaId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      alt_text: alt,
      variant_id: uuid.nullable(),
      clear_variant: z.boolean(),
    }),
    read: (f) => {
      const variantId = optional(f, "variant_id");
      return {
        alt_text: text(f, "alt_text"),
        variant_id: variantId,
        clear_variant: variantId === null,
      };
    },
    invalid: "Describe the image in up to 300 characters.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/products/{product_id}/media/{media_id}", {
        params: { path: { product_id: id, media_id: mediaId } },
        body,
      }),
    revalidate: [productPage(id)],
  });
}

export async function deleteMedia(
  id: string,
  mediaId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/products/{product_id}/media/{media_id}", {
        params: { path: { product_id: id, media_id: mediaId } },
      }),
    revalidate: [productPage(id)],
    notice: "Image removed.",
  });
}

export async function reorderMedia(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(100) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/media/order", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: [productPage(id)],
    notice: "Order saved. The first image is the cover.",
  });
}
