"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import {
  CODE,
  FONT_FAMILIES,
  parseZonesField,
  rulesFrom,
  rulesSchema,
  zonesSchema,
} from "@/lib/customization-form";
import { all, checked, money, mutate, optional, text, whole } from "@/lib/mutation";

import { customizationPage, productPage } from "../../routes.ts";

const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const code = z.string().regex(CODE).max(64);
const label = z.string().min(1).max(120);
const help = z.string().min(1).max(300).nullable();
// A design option adds at most ₹1,00,000 (the API enforces the same cap).
const modifier = z.int().min(0).max(100_000_00);
const leadDays = z.int().min(0).max(365);
const hex = z.string().regex(/^#[0-9A-Fa-f]{6}$/);
const font = z.enum(FONT_FAMILIES);

/** Same limits as the API: checked here first so a wrong file is not sent at all. */
const IMAGE_TYPES: ReadonlySet<string> = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
const imageSchema = z.object({
  image: z
    .instanceof(File)
    .refine((file) => file.size > 0 && file.size <= MAX_IMAGE_BYTES)
    .refine((file) => IMAGE_TYPES.has(file.type)),
});
const IMAGE_INVALID = "Choose a JPEG, PNG or WebP image of up to 15 MB.";

function pages(id: string): string[] {
  return [customizationPage(id), productPage(id)];
}

function fields(form: FormData): Parameters<typeof rulesFrom>[1] {
  return {
    text: (name) => text(form, name),
    all: (name) => all(form, name),
    checked: (name) => checked(form, name),
  };
}

/** Price only when the admin may set prices (the input is not rendered otherwise). */
function priced(form: FormData, body: Record<string, unknown>): Record<string, unknown> {
  const price = money(form, "price");
  if (price !== undefined) body["price_modifier_minor"] = price ?? 0;
  return body;
}

async function imageBody(image: File): Promise<{
  body: string;
  bodySerializer: () => Uint8Array;
  headers: { "Content-Type": string };
}> {
  const bytes = new Uint8Array(await image.arrayBuffer());
  // The API takes the raw image as the body; the server re-checks type, size and shape.
  return { body: "", bodySerializer: () => bytes, headers: { "Content-Type": image.type } };
}

// ---------------------------------------------------------------- template

export async function uploadMockup(
  id: string,
  side: "front" | "back",
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: imageSchema,
    read: (f) => ({ image: f.get("image") }),
    invalid: IMAGE_INVALID,
    call: async (api, { image }) =>
      api.POST("/admin/catalog/products/{product_id}/customization/mockups/{side}", {
        params: { path: { product_id: id, side } },
        ...(await imageBody(image)),
      }),
    revalidate: pages(id),
    notice: side === "front" ? "Front mockup saved." : "Back mockup saved.",
  });
}

export async function updateSettings(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      is_enabled: z.boolean(),
      allow_custom_hex: z.boolean(),
      max_upload_bytes: z
        .int()
        .min(1024 * 1024)
        .max(25 * 1024 * 1024),
      min_upload_dpi: z.int().min(72).max(1200),
      remove_back: z.literal(false),
    }),
    read: (f) => ({
      expected_updated_at: text(f, "expected_updated_at"),
      is_enabled: checked(f, "is_enabled"),
      allow_custom_hex: checked(f, "allow_custom_hex"),
      max_upload_bytes: whole(f, "max_upload_mb") * 1024 * 1024,
      min_upload_dpi: whole(f, "min_upload_dpi"),
      remove_back: false,
    }),
    invalid: "Uploads may be 1–25 MB, and the resolution check 72–1200 DPI.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/customization", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: pages(id),
  });
}

export async function saveZones(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      zones: zonesSchema,
      remove_back: z.literal(false),
    }),
    read: (f) => ({
      expected_updated_at: text(f, "expected_updated_at"),
      zones: parseZonesField(text(f, "zones")),
      remove_back: false,
    }),
    invalid:
      "Check the zones: a unique id (lower-case letters, digits, hyphens), a name, a position " +
      "and size inside the mockup in percent, at least one method, and 5–2000 mm if given.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/customization", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: pages(id),
    notice: "Zones saved.",
  });
}

export async function removeBack(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ expected_updated_at: version, remove_back: z.literal(true) }),
    read: (f) => ({ expected_updated_at: text(f, "expected_updated_at"), remove_back: true }),
    invalid: "Reload the page and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/customization", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: pages(id),
    notice: "Back mockup removed.",
  });
}

// ---------------------------------------------------------------- options

export async function createOption(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      kind: z.enum(["color", "material", "image", "text", "font"]),
      code,
      label,
      help_text: help,
      is_required: z.boolean(),
      price_modifier_minor: modifier,
      lead_time_modifier_days: leadDays,
      rules: rulesSchema,
    }),
    read: (f) => {
      const kind = text(f, "kind");
      return priced(f, {
        kind,
        code: text(f, "code"),
        label: text(f, "label"),
        help_text: optional(f, "help_text"),
        is_required: checked(f, "is_required"),
        price_modifier_minor: 0,
        lead_time_modifier_days: whole(f, "lead_days"),
        rules: rulesFrom(kind, fields(f)),
      });
    },
    invalid:
      "Check the option: a code of lower-case letters, digits and hyphens, a name, a price in " +
      "rupees, 0–365 extra days, and for images and text at least one zone and the limits.",
    call: (api, body) =>
      api.POST("/admin/catalog/products/{product_id}/customization/options", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: pages(id),
    notice: "Option added.",
  });
}

export async function updateOption(
  id: string,
  optionId: string,
  kind: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      label,
      help_text: help,
      is_required: z.boolean(),
      price_modifier_minor: modifier.exactOptional(),
      lead_time_modifier_days: leadDays,
      rules: rulesSchema.exactOptional(),
    }),
    read: (f) => {
      const rules = rulesFrom(kind, fields(f));
      return priced(f, {
        expected_updated_at: text(f, "expected_updated_at"),
        label: text(f, "label"),
        help_text: optional(f, "help_text"),
        is_required: checked(f, "is_required"),
        lead_time_modifier_days: whole(f, "lead_days"),
        ...(Object.keys(rules).length === 0 ? {} : { rules }),
      });
    },
    invalid:
      "Check the option: a name, a price in rupees, 0–365 extra days, and for images and text " +
      "at least one zone and the limits.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/products/{product_id}/customization/options/{option_id}", {
        params: { path: { product_id: id, option_id: optionId } },
        body,
      }),
    revalidate: pages(id),
  });
}

export async function deleteOption(
  id: string,
  optionId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/products/{product_id}/customization/options/{option_id}", {
        params: { path: { product_id: id, option_id: optionId } },
      }),
    revalidate: pages(id),
    notice: "Option removed.",
  });
}

export async function reorderOptions(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(200) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/products/{product_id}/customization/options/order", {
        params: { path: { product_id: id } },
        body,
      }),
    revalidate: pages(id),
    notice: "Order saved. Customers see the steps in this order.",
  });
}

// ---------------------------------------------------------------- values

function valueFields(form: FormData): Record<string, unknown> {
  const hexColor = optional(form, "hex_color");
  const family = optional(form, "font_family");
  return priced(form, {
    label: text(form, "label"),
    ...(hexColor === null ? {} : { hex_color: hexColor }),
    ...(family === null ? {} : { font_family: family }),
    lead_time_modifier_days: whole(form, "lead_days"),
    is_active: checked(form, "is_active"),
  });
}

const VALUE_INVALID =
  "Check the value: a name, a colour as #RRGGBB, a font from the list, a price in rupees and " +
  "0–365 extra days.";

export async function createValue(
  id: string,
  optionId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      code,
      label,
      hex_color: hex.exactOptional(),
      font_family: font.exactOptional(),
      price_modifier_minor: modifier,
      lead_time_modifier_days: leadDays,
      is_active: z.boolean(),
    }),
    read: (f) => ({ price_modifier_minor: 0, ...valueFields(f), code: text(f, "code") }),
    invalid: VALUE_INVALID,
    call: (api, body) =>
      api.POST("/admin/catalog/products/{product_id}/customization/options/{option_id}/values", {
        params: { path: { product_id: id, option_id: optionId } },
        body,
      }),
    revalidate: pages(id),
    notice: "Value added.",
  });
}

export async function updateValue(
  id: string,
  valueId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      expected_updated_at: version,
      label,
      hex_color: hex.exactOptional(),
      font_family: font.exactOptional(),
      price_modifier_minor: modifier.exactOptional(),
      lead_time_modifier_days: leadDays,
      is_active: z.boolean(),
    }),
    read: (f) => ({ ...valueFields(f), expected_updated_at: text(f, "expected_updated_at") }),
    invalid: VALUE_INVALID,
    call: (api, body) =>
      api.PATCH("/admin/catalog/products/{product_id}/customization/values/{value_id}", {
        params: { path: { product_id: id, value_id: valueId } },
        body,
      }),
    revalidate: pages(id),
  });
}

export async function deleteValue(
  id: string,
  valueId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/products/{product_id}/customization/values/{value_id}", {
        params: { path: { product_id: id, value_id: valueId } },
      }),
    revalidate: pages(id),
    notice: "Value removed.",
  });
}

export async function reorderValues(
  id: string,
  optionId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(200) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT(
        "/admin/catalog/products/{product_id}/customization/options/{option_id}/values/order",
        { params: { path: { product_id: id, option_id: optionId } }, body },
      ),
    revalidate: pages(id),
    notice: "Order saved.",
  });
}

export async function uploadSwatch(
  id: string,
  valueId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: imageSchema,
    read: (f) => ({ image: f.get("image") }),
    invalid: IMAGE_INVALID,
    call: async (api, { image }) =>
      api.POST("/admin/catalog/products/{product_id}/customization/values/{value_id}/swatch", {
        params: { path: { product_id: id, value_id: valueId } },
        ...(await imageBody(image)),
      }),
    revalidate: pages(id),
    notice: "Swatch saved.",
  });
}
