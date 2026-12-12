"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import type { Schemas } from "@/lib/admin-api";
import { fromIndiaTime, toBasisPoints } from "@/lib/form-values";
import { toPaise } from "@/lib/money-input";
import { all, checked, mutate, optional, text, whole } from "@/lib/mutation";

/** Marketing as the signed-in admin: coupons, collections, banners and the homepage. */

const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const slug = z
  .string()
  .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
  .max(120);
const instant = z.iso.datetime({ offset: true }).nullable();
const COUPONS = "/marketing/coupons";
const COLLECTIONS = "/marketing/collections";
const BANNERS = "/marketing/banners";
const HOMEPAGE = "/marketing/homepage";

/** An optional datetime-local field read as India time; left as typed (and so refused by
 * the schema) when it is not a date. */
function moment(form: FormData, name: string): string | null {
  const value = text(form, name);
  if (value === "") return null;
  return fromIndiaTime(value) ?? value;
}

function rupeesOrNull(form: FormData, name: string): number | null {
  const value = text(form, name);
  if (value === "") return null;
  return toPaise(value) ?? Number.NaN;
}

function countOrNull(form: FormData, name: string): number | null {
  return text(form, name) === "" ? null : whole(form, name);
}

// ---------------------------------------------------------------- coupons

const couponSchema = z
  .object({
    code: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$/),
    description: z.string().max(300),
    discount_type: z.enum(["percentage", "fixed_amount", "free_shipping"]),
    value: z.int().min(0).max(100_000_000),
    min_subtotal_minor: z.int().min(0).max(100_000_000).nullable(),
    max_discount_minor: z.int().min(1).max(100_000_000).nullable(),
    starts_at: instant,
    ends_at: instant,
    usage_limit: z.int().min(1).max(1_000_000).nullable(),
    per_customer_limit: z.int().min(1).max(1000).nullable(),
    is_active: z.boolean(),
    rules: z.object({
      product_ids: z.array(uuid).max(500),
      category_ids: z.array(uuid).max(200),
      first_order_only: z.boolean(),
    }),
  })
  .refine((c) => c.discount_type === "free_shipping" || c.value > 0);

type CouponInput = z.infer<typeof couponSchema>;

function couponValue(form: FormData, kind: string): number {
  if (kind === "free_shipping") return 0;
  const raw = text(form, "value");
  return (kind === "percentage" ? toBasisPoints(raw) : toPaise(raw)) ?? Number.NaN;
}

function coupon(form: FormData): unknown {
  const kind = text(form, "discount_type");
  return {
    code: text(form, "code"),
    description: text(form, "description"),
    discount_type: kind,
    value: couponValue(form, kind),
    min_subtotal_minor: rupeesOrNull(form, "min_subtotal"),
    max_discount_minor: rupeesOrNull(form, "max_discount"),
    starts_at: moment(form, "starts_at"),
    ends_at: moment(form, "ends_at"),
    usage_limit: countOrNull(form, "usage_limit"),
    per_customer_limit: countOrNull(form, "per_customer_limit"),
    is_active: checked(form, "is_active"),
    rules: {
      product_ids: all(form, "product_ids"),
      category_ids: all(form, "category_ids"),
      first_order_only: checked(form, "first_order_only"),
    },
  };
}

const COUPON_INVALID =
  "Check the coupon: a code of 3 to 40 letters, numbers, - or _; a percentage between 0.01 and " +
  "100 or an amount in rupees; dates as shown; and whole numbers for the limits.";

function couponBody(input: CouponInput): Schemas["CouponSpec"] {
  return { ...input, code: input.code.toUpperCase() };
}

export async function createCoupon(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: couponSchema,
    read: coupon,
    invalid: COUPON_INVALID,
    call: (api, input) => api.POST("/admin/marketing/coupons", { body: couponBody(input) }),
    revalidate: [COUPONS],
    next: (made) => `${COUPONS}/${made.id}`,
  });
}

export async function updateCoupon(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: couponSchema, version }),
    read: (f) => ({ value: coupon(f), version: text(f, "version") }),
    invalid: COUPON_INVALID,
    call: (api, input) =>
      api.PUT("/admin/marketing/coupons/{coupon_id}", {
        params: { path: { coupon_id: uuid.parse(id) } },
        body: { value: couponBody(input.value), version: input.version },
      }),
    revalidate: [COUPONS, `${COUPONS}/${id}`],
  });
}

export async function deleteCoupon(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/marketing/coupons/{coupon_id}", {
        params: { path: { coupon_id: uuid.parse(id) } },
      }),
    revalidate: [COUPONS],
    redirectTo: COUPONS,
  });
}

// ---------------------------------------------------------------- collections

const collectionSchema = z.object({
  slug,
  title: z.string().min(1).max(120),
  description: z.string().max(1000),
  status: z.enum(["draft", "published"]),
});

function collection(form: FormData): unknown {
  return {
    slug: text(form, "slug"),
    title: text(form, "title"),
    description: text(form, "description"),
    status: checked(form, "published") ? "published" : "draft",
  };
}

const COLLECTION_INVALID =
  "Give the collection a title and a URL slug (lowercase letters, numbers and hyphens).";

export async function createCollection(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: collectionSchema,
    read: collection,
    invalid: COLLECTION_INVALID,
    call: (api, body) => api.POST("/admin/marketing/collections", { body }),
    revalidate: [COLLECTIONS],
    next: (made) => `${COLLECTIONS}/${made.id}`,
  });
}

export async function updateCollection(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: collectionSchema, version }),
    read: (f) => ({ value: collection(f), version: text(f, "version") }),
    invalid: COLLECTION_INVALID,
    call: (api, body) =>
      api.PUT("/admin/marketing/collections/{collection_id}", {
        params: { path: { collection_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [COLLECTIONS, `${COLLECTIONS}/${id}`],
  });
}

/** Saves the products in the order given as repeated `ids` (also used to add and remove). */
export async function setCollectionProducts(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ product_ids: z.array(uuid).max(200) }),
    read: (f) => ({ product_ids: all(f, "ids") }),
    invalid: "That list of products could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/marketing/collections/{collection_id}/products", {
        params: { path: { collection_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`${COLLECTIONS}/${id}`, COLLECTIONS],
    notice: "Products saved.",
  });
}

export async function deleteCollection(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/marketing/collections/{collection_id}", {
        params: { path: { collection_id: uuid.parse(id) } },
      }),
    revalidate: [COLLECTIONS, HOMEPAGE],
    redirectTo: COLLECTIONS,
  });
}

// ---------------------------------------------------------------- banners

const bannerSchema = z
  .object({
    placement: z.enum(["home_hero", "announcement_bar", "category_header", "editorial"]),
    title: z.string().min(1).max(160),
    subtitle: z.string().max(300).nullable(),
    cta_label: z.string().min(1).max(40).nullable(),
    cta_url: z
      .string()
      .regex(/^(\/[^/\s][^\s]*|\/|https:\/\/[^\s]+)$/)
      .max(2048)
      .nullable(),
    theme: z.enum(["ivory", "noir"]),
    starts_at: instant,
    ends_at: instant,
    is_active: z.boolean(),
  })
  .refine((b) => (b.cta_label === null) === (b.cta_url === null));

function banner(form: FormData): unknown {
  return {
    placement: text(form, "placement"),
    title: text(form, "title"),
    subtitle: optional(form, "subtitle"),
    cta_label: optional(form, "cta_label"),
    cta_url: optional(form, "cta_url"),
    theme: text(form, "theme"),
    starts_at: moment(form, "starts_at"),
    ends_at: moment(form, "ends_at"),
    is_active: checked(form, "is_active"),
  };
}

const BANNER_INVALID =
  "Check the banner: a title, both a button label and a link (a site path like /stoles or an " +
  "https:// address) or neither, and dates as shown.";

export async function createBanner(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: bannerSchema,
    read: banner,
    invalid: BANNER_INVALID,
    call: (api, body) => api.POST("/admin/marketing/banners", { body }),
    revalidate: [BANNERS],
    next: (made) => `${BANNERS}/${made.id}`,
  });
}

export async function updateBanner(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: bannerSchema, version }),
    read: (f) => ({ value: banner(f), version: text(f, "version") }),
    invalid: BANNER_INVALID,
    call: (api, body) =>
      api.PUT("/admin/marketing/banners/{banner_id}", {
        params: { path: { banner_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [BANNERS, `${BANNERS}/${id}`],
  });
}

export async function deleteBanner(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/marketing/banners/{banner_id}", {
        params: { path: { banner_id: uuid.parse(id) } },
      }),
    revalidate: [BANNERS],
    redirectTo: BANNERS,
  });
}

const IMAGE_TYPES: ReadonlySet<string> = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;

export async function setBannerImage(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      image: z
        .instanceof(File)
        .refine((file) => file.size > 0 && file.size <= MAX_IMAGE_BYTES)
        .refine((file) => IMAGE_TYPES.has(file.type)),
      alt_text: z.string().min(1).max(300),
    }),
    read: (f) => ({ image: f.get("image"), alt_text: text(f, "alt_text") }),
    invalid: "Choose a JPEG, PNG or WebP image of up to 15 MB, and describe it in the alt text.",
    call: async (api, { image, alt_text: altText }) => {
      const bytes = new Uint8Array(await image.arrayBuffer());
      return api.PUT("/admin/marketing/banners/{banner_id}/image", {
        params: { path: { banner_id: uuid.parse(id) }, query: { alt_text: altText } },
        // The API takes the raw image as the body; the server re-checks type and size.
        body: "",
        bodySerializer: () => bytes,
        headers: { "Content-Type": image.type },
      });
    },
    revalidate: [`${BANNERS}/${id}`, BANNERS],
    notice: "Image saved.",
  });
}

export async function removeBannerImage(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/marketing/banners/{banner_id}/image", {
        params: { path: { banner_id: uuid.parse(id) } },
      }),
    revalidate: [`${BANNERS}/${id}`, BANNERS],
    notice: "Image removed.",
  });
}

// ---------------------------------------------------------------- homepage

type SectionIn = Schemas["SectionIn"];

const sectionSchema = z.object({
  kind: z.enum(["hero", "categories", "featured_collection", "editorial", "new_arrivals"]),
  heading: z.string().max(120).nullable(),
  banner_id: uuid.nullable(),
  collection_id: uuid.nullable(),
  is_active: z.boolean(),
});

/**
 * The arrangement the editor loaded, sent back as JSON in `layout`, with its `version`.
 * Every homepage action edits that and saves the whole arrangement, so a change someone else
 * saved meanwhile is refused (stale) rather than silently merged.
 */
const layoutSchema = z.object({
  sections: z.array(sectionSchema.extend({ id: uuid })).max(20),
  version: version.nullable(),
});

function loaded(form: FormData): unknown {
  try {
    return {
      ...z
        .object({})
        .loose()
        .parse(JSON.parse(text(form, "layout"))),
      version: optional(form, "version"),
    };
  } catch {
    return null;
  }
}

function strip(section: z.infer<typeof sectionSchema>): SectionIn {
  return {
    kind: section.kind,
    heading: section.heading,
    banner_id: section.banner_id,
    collection_id: section.collection_id,
    is_active: section.is_active,
  };
}

const LAYOUT_INVALID = "The homepage could not be read. Reload the page and try again.";

async function saveLayout(
  previous: FormState,
  form: FormData,
  change: (
    sections: z.infer<typeof layoutSchema>["sections"],
    form: FormData,
  ) => SectionIn[] | null,
  notice: string,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ sections: z.array(sectionSchema).max(20), version: version.nullable() }),
    read: (f) => {
      const layout = layoutSchema.safeParse(loaded(f));
      if (!layout.success) return null;
      return { sections: change(layout.data.sections, f), version: layout.data.version };
    },
    invalid: LAYOUT_INVALID,
    call: (api, body) => api.PUT("/admin/marketing/homepage", { body }),
    revalidate: [HOMEPAGE],
    notice,
  });
}

export async function addSection(previous: FormState, form: FormData): Promise<FormState> {
  return saveLayout(
    previous,
    form,
    (sections, f) => {
      const added = sectionSchema.safeParse({
        kind: text(f, "kind"),
        heading: optional(f, "heading"),
        banner_id: optional(f, "banner_id"),
        collection_id: optional(f, "collection_id"),
        is_active: true,
      });
      return added.success ? [...sections.map(strip), added.data] : null;
    },
    "Section added.",
  );
}

export async function reorderSections(previous: FormState, form: FormData): Promise<FormState> {
  return saveLayout(
    previous,
    form,
    (sections, f) => {
      const ids = all(f, "ids");
      const byId = new Map(sections.map((s) => [s.id, s]));
      if (ids.length !== sections.length || ids.some((id) => !byId.has(id))) return null;
      return ids.flatMap((id) => {
        const section = byId.get(id);
        return section === undefined ? [] : [strip(section)];
      });
    },
    "Order saved.",
  );
}

export async function removeSection(previous: FormState, form: FormData): Promise<FormState> {
  return saveLayout(
    previous,
    form,
    (sections, f) => {
      const gone = text(f, "section_id");
      return sections.filter((s) => s.id !== gone).map(strip);
    },
    "Section removed.",
  );
}

export async function toggleSection(previous: FormState, form: FormData): Promise<FormState> {
  return saveLayout(
    previous,
    form,
    (sections, f) => {
      const target = text(f, "section_id");
      return sections.map((s) => strip(s.id === target ? { ...s, is_active: !s.is_active } : s));
    },
    "Saved.",
  );
}
