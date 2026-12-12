"use server";

import { errorMessage, reach, verifyCsrfValue } from "@repo/auth";
import { refresh } from "next/cache";
import { z } from "zod";

import { authConfig } from "@/lib/auth";
import { currentOwner, ownerApi } from "@/lib/customization";
import type { DesignSpec, Quote } from "@/lib/design";

/**
 * The customizer's server calls. Arguments come from the browser, so each is validated here
 * (shapes and sizes) and again by the API (meaning, prices, ownership). The API is the only
 * source of prices and dates.
 */

const uuid = z.uuid();
const code = z
  .string()
  .regex(/^[a-z0-9]+(-[a-z0-9]+)*$/)
  .max(64);
const hex = z.string().regex(/^#[0-9A-Fa-f]{6}$/);
const fraction = z.number().min(0).max(1);
const placementSchema = z.object({
  x: fraction,
  y: fraction,
  scale: z.number().gt(0).max(4),
  rotation: z.number().min(-180).max(180),
});

const selection = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("color"),
    option: code,
    value: code.exactOptional(),
    custom_hex: hex.exactOptional(),
  }),
  z.object({ kind: z.literal("material"), option: code, value: code }),
  z.object({ kind: z.literal("font"), option: code, value: code }),
  z.object({
    kind: z.literal("text"),
    option: code,
    zone: code,
    text: z.string().min(1).max(200),
    color_hex: hex.exactOptional(),
  }),
  z.object({
    kind: z.literal("image"),
    option: code,
    zone: code,
    upload_id: uuid,
    placement: placementSchema,
  }),
]);
const specSchema = z.object({ version: z.literal(1), selections: z.array(selection).max(20) });

const designInput = z.object({
  productId: uuid,
  variantId: uuid.nullable(),
  spec: specSchema,
});

const STALE = "This page has expired. Reload it to carry on; your design is kept.";
const UNREACHABLE = "We couldn't reach the atelier just now. Please try again.";

export type ActionResult<T> =
  | { readonly ok: true; readonly data: T }
  | { readonly ok: false; readonly message: string; readonly signIn?: true };

function refused<T>(message: string): ActionResult<T> {
  return { ok: false, message };
}

interface Outcome<T> {
  readonly data?: T;
  readonly error?: unknown;
}

function settle<T>(result: Outcome<T> | undefined): ActionResult<T> {
  if (result === undefined) return refused(UNREACHABLE);
  if (result.data === undefined) return refused(errorMessage(result.error));
  return { ok: true, data: result.data };
}

function asSpec(spec: z.infer<typeof specSchema>): DesignSpec {
  return spec;
}

export async function quoteDesign(csrf: string, input: unknown): Promise<ActionResult<Quote>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = designInput.safeParse(input);
  if (!parsed.success) return refused("This design could not be read. Reload and try again.");
  const owner = await currentOwner(true);
  if (owner === null) return refused(STALE);
  const { productId, variantId, spec } = parsed.data;
  return settle(
    await reach(
      ownerApi(owner).POST("/customization/quote", {
        body: { product_id: productId, variant_id: variantId, spec: asSpec(spec) },
      }),
    ),
  );
}

export interface Saved {
  readonly id: string;
  readonly shareToken: string | null;
  readonly quote: Quote;
}

/** Saves to the account: a new design, or the shopper's existing one when `designId` is set. */
export async function saveDesign(
  csrf: string,
  designId: string | null,
  name: string,
  input: unknown,
): Promise<ActionResult<Saved>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = designInput.safeParse(input);
  const label = z.string().trim().max(120).safeParse(name);
  const id = uuid.nullable().safeParse(designId);
  if (!parsed.success || !label.success || !id.success) {
    return refused("This design could not be read. Reload and try again.");
  }
  const owner = await currentOwner(false);
  if (owner?.signedIn !== true) {
    return { ok: false, message: "Sign in to save your design to your account.", signIn: true };
  }
  const { productId, variantId, spec } = parsed.data;
  const body = {
    variant_id: variantId,
    name: label.data === "" ? null : label.data,
    spec: asSpec(spec),
  };
  const api = ownerApi(owner);
  const result = await reach(
    id.data === null
      ? api.POST("/customization/designs", { body: { ...body, product_id: productId } })
      : api.PUT("/customization/designs/{design_id}", {
          params: { path: { design_id: id.data } },
          body,
        }),
  );
  const saved = settle(result);
  if (!saved.ok) return saved;
  return {
    ok: true,
    data: { id: saved.data.id, shareToken: saved.data.share_token, quote: saved.data.quote },
  };
}

/** Creates a fresh share link (or revokes it); returns the token, or null once revoked. */
export async function setShared(
  csrf: string,
  designId: string,
  shared: boolean,
): Promise<ActionResult<string | null>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const id = uuid.safeParse(designId);
  if (!id.success) return refused("This design could not be found.");
  const owner = await currentOwner(false);
  if (owner?.signedIn !== true) {
    return { ok: false, message: "Sign in to share your design.", signIn: true };
  }
  const params = { params: { path: { design_id: id.data } } };
  const api = ownerApi(owner);
  const result = settle(
    await reach(
      shared
        ? api.POST("/customization/designs/{design_id}/share", params)
        : api.DELETE("/customization/designs/{design_id}/share", params),
    ),
  );
  return result.ok ? { ok: true, data: result.data.share_token } : result;
}

export interface FreshPreview {
  readonly uploadId: string;
  readonly previewUrl: string;
}

/** Preview links are short-lived; the canvas asks for fresh ones when an image stops loading. */
export async function refreshPreviews(csrf: string): Promise<ActionResult<FreshPreview[]>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const owner = await currentOwner(false);
  if (owner === null) return { ok: true, data: [] };
  const result = settle(await reach(ownerApi(owner).GET("/customization/uploads")));
  if (!result.ok) return result;
  return {
    ok: true,
    data: result.data.map((upload) => ({ uploadId: upload.id, previewUrl: upload.preview_url })),
  };
}

/**
 * Adds the design to the bag: saved first (a guest's design is kept with their session and
 * moves to the account at sign-in), then added as a line the API prices from the design.
 * Returns the design's id so the page can keep editing the same design.
 */
export async function addDesignToBag(
  csrf: string,
  designId: string | null,
  name: string,
  input: unknown,
): Promise<ActionResult<string>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = designInput.safeParse(input);
  const label = z.string().trim().max(120).safeParse(name);
  const id = uuid.nullable().safeParse(designId);
  if (!parsed.success || !label.success || !id.success) {
    return refused("This design could not be read. Reload and try again.");
  }
  const { productId, variantId, spec } = parsed.data;
  if (variantId === null) return refused("Choose an option first.");
  const owner = await currentOwner(true);
  if (owner === null) return refused(STALE);
  const body = {
    variant_id: variantId,
    name: label.data === "" ? null : label.data,
    spec: asSpec(spec),
  };
  const api = ownerApi(owner);
  const saved = settle(
    await reach(
      id.data === null
        ? api.POST("/customization/designs", { body: { ...body, product_id: productId } })
        : api.PUT("/customization/designs/{design_id}", {
            params: { path: { design_id: id.data } },
            body,
          }),
    ),
  );
  if (!saved.ok) return saved;
  const added = settle(
    await reach(
      api.POST("/cart/items", {
        body: { variant_id: variantId, design_id: saved.data.id, quantity: 1, gift_wrap: false },
      }),
    ),
  );
  if (!added.ok) return added;
  // The header's bag count is in the shared layout: re-render it.
  refresh();
  return { ok: true, data: saved.data.id };
}
