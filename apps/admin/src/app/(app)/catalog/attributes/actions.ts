"use server";

import type { FormState } from "@repo/auth/forms";
import type { Route } from "next";
import { z } from "zod";

import { all, checked, mutate, optional, text } from "@/lib/mutation";

const LIST: Route = "/catalog/attributes";
const label = z.string().min(1).max(80);
const hex = z.string().regex(/^#[0-9A-Fa-f]{6}$/);
const version = z.iso.datetime({ offset: true });
const uuid = z.uuid();

function page(id: string): Route<`/catalog/attributes/${string}`> {
  return `/catalog/attributes/${id}`;
}

export async function createAttribute(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      code: z
        .string()
        .regex(/^[a-z][a-z0-9_]*$/)
        .max(64),
      name: label,
      kind: z.enum(["select", "multiselect", "text", "number", "boolean", "color"]),
      is_variant_axis: z.boolean(),
      is_filterable: z.boolean(),
      unit: z.string().max(16).nullable(),
    }),
    read: (f) => ({
      code: text(f, "code"),
      name: text(f, "name"),
      kind: text(f, "kind"),
      is_variant_axis: checked(f, "is_variant_axis"),
      is_filterable: checked(f, "is_filterable"),
      unit: optional(f, "unit"),
    }),
    invalid:
      "Check the code (lowercase letters, digits and underscores, starting with a letter) and name.",
    call: (api, body) => api.POST("/admin/catalog/attributes", { body }),
    revalidate: [LIST],
    next: (attribute) => page(attribute.id),
  });
}

export async function updateAttribute(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      name: label,
      is_filterable: z.boolean(),
      unit: z.string().max(16).nullable(),
      expected_updated_at: version,
    }),
    read: (f) => ({
      name: text(f, "name"),
      is_filterable: checked(f, "is_filterable"),
      unit: optional(f, "unit"),
      expected_updated_at: text(f, "expected_updated_at"),
    }),
    invalid: "Enter a name of up to 80 characters.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/attributes/{attribute_id}", {
        params: { path: { attribute_id: id } },
        body,
      }),
    revalidate: [LIST, page(id)],
  });
}

export async function deleteAttribute(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/catalog/attributes/{attribute_id}", {
        params: { path: { attribute_id: id } },
      }),
    revalidate: [LIST],
    redirectTo: LIST,
  });
}

export async function addValue(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      code: z
        .string()
        .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
        .max(64),
      label,
      hex_color: hex.nullable(),
    }),
    read: (f) => ({
      code: text(f, "code"),
      label: text(f, "label"),
      hex_color: optional(f, "hex_color"),
    }),
    invalid: "Check the value: a code like noir or size-90, a label, and a colour like #1A1A1A.",
    call: (api, body) =>
      api.POST("/admin/catalog/attributes/{attribute_id}/values", {
        params: { path: { attribute_id: id } },
        body,
      }),
    revalidate: [page(id)],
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
    schema: z.object({ label, hex_color: hex.nullable() }),
    read: (f) => ({ label: text(f, "label"), hex_color: optional(f, "hex_color") }),
    invalid: "Enter a label and, for colours, a hex colour like #1A1A1A.",
    call: (api, body) =>
      api.PATCH("/admin/catalog/attributes/{attribute_id}/values/{value_id}", {
        params: { path: { attribute_id: id, value_id: valueId } },
        body,
      }),
    revalidate: [page(id)],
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
      api.DELETE("/admin/catalog/attributes/{attribute_id}/values/{value_id}", {
        params: { path: { attribute_id: id, value_id: valueId } },
      }),
    revalidate: [page(id)],
    notice: "Value deleted.",
  });
}

export async function reorderValues(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ ids: z.array(uuid).min(1).max(500) }),
    read: (f) => ({ ids: all(f, "ids") }),
    invalid: "The order could not be read. Reload and try again.",
    call: (api, body) =>
      api.PUT("/admin/catalog/attributes/{attribute_id}/values/order", {
        params: { path: { attribute_id: id } },
        body,
      }),
    revalidate: [page(id)],
    notice: "Order saved.",
  });
}
