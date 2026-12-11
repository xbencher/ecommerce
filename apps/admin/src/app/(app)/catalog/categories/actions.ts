"use server";

import type { FormState } from "@repo/auth/forms";
import type { Route } from "next";
import { z } from "zod";

import { adminApi, must } from "@/lib/admin-api";
import { all, checked, mutate, optional, text } from "@/lib/mutation";
import { seoInput, seoSchema, SEO_INVALID } from "@/lib/seo-form";

const slug = z
  .string()
  .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
  .max(120);
const name = z.string().min(1).max(120);
const description = z.string().max(2000);
const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const LIST: Route = "/catalog/categories";

interface Details {
  readonly name: string;
  readonly slug: string;
  readonly parent_id: string | null;
  readonly description: string;
  readonly is_active: boolean;
}

function details(form: FormData): Details {
  return {
    name: text(form, "name"),
    slug: text(form, "slug"),
    parent_id: optional(form, "parent_id"),
    description: text(form, "description"),
    is_active: checked(form, "is_active"),
  };
}

const detailsSchema = z.object({
  name,
  slug,
  parent_id: uuid.nullable(),
  description,
  is_active: z.boolean(),
});

const INVALID =
  "Check the name and URL slug (lowercase letters, numbers and hyphens, e.g. silk-scarves).";

export async function createCategory(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: detailsSchema,
    read: details,
    invalid: INVALID,
    call: (api, body) => api.POST("/admin/catalog/categories", { body }),
    revalidate: [LIST],
    notice: "Category created.",
  });
}

export async function updateCategory(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: detailsSchema.extend({ expected_updated_at: version }),
    read: (f) => ({ ...details(f), expected_updated_at: text(f, "expected_updated_at") }),
    invalid: INVALID,
    call: (api, body) =>
      api.PATCH("/admin/catalog/categories/{category_id}", {
        params: { path: { category_id: id } },
        body,
      }),
    revalidate: [LIST, `${LIST}/${id}`],
  });
}

export async function deleteCategory(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/categories/{category_id}", {
        params: { path: { category_id: id } },
      }),
    revalidate: [LIST],
    redirectTo: LIST,
  });
}

export async function reorderCategories(
  parentId: string | null,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(500) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/categories/order", {
        params: { query: parentId === null ? {} : { parent_id: parentId } },
        body,
      }),
    revalidate: [LIST, ...(parentId === null ? [] : [`${LIST}/${parentId}`])],
    notice: "Order saved.",
  });
}

/** The attribute form lists every attribute; checked ones are linked, in the given order. */
export async function setCategoryAttributes(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      attributes: z.array(z.object({ attribute_id: uuid, is_required: z.boolean() })).max(100),
    }),
    read: (f) => {
      const required = new Set(all(f, "required"));
      return {
        attributes: all(f, "attribute").map((attributeId) => ({
          attribute_id: attributeId,
          is_required: required.has(attributeId),
        })),
      };
    },
    invalid: "The attribute list could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/categories/{category_id}/attributes", {
        params: { path: { category_id: id } },
        body,
      }),
    revalidate: [`${LIST}/${id}`],
  });
}

/** Reorder linked attributes, keeping each one's "required" flag as currently saved. */
export async function reorderCategoryAttributes(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  const api = await adminApi();
  const current = await must(
    api.GET("/admin/catalog/categories/{category_id}/attributes", {
      params: { path: { category_id: id } },
    }),
  );
  const required = new Map(current.map((link) => [link.attribute_id, link.is_required]));
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(100) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (client, { ids }) =>
      client.PUT("/admin/catalog/categories/{category_id}/attributes", {
        params: { path: { category_id: id } },
        body: {
          attributes: ids.map((attributeId) => ({
            attribute_id: attributeId,
            is_required: required.get(attributeId) ?? false,
          })),
        },
      }),
    revalidate: [`${LIST}/${id}`],
    notice: "Order saved.",
  });
}

export async function setCategorySeo(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: seoSchema,
    read: seoInput,
    invalid: SEO_INVALID,
    call: (api, body) =>
      api.PUT("/admin/catalog/categories/{category_id}/seo", {
        params: { path: { category_id: id } },
        body,
      }),
    revalidate: [`${LIST}/${id}`],
  });
}
