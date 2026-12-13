"use server";

import { failed, field, reach, rejected, STALE_FORM, verifyCsrf } from "@repo/auth";
import type { FormState } from "@repo/auth/forms";
import { refresh, revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";

import { customerApiOrNull, type SavedAddress } from "@/lib/account";
import { authConfig } from "@/lib/auth";
import { currentOwner, ownerApi } from "@/lib/customization";

/**
 * Account Server Actions. Each checks the form token, then asks the API as the signed-in
 * customer; the API decides what belongs to them. Shapes are checked here only to give a
 * clear message; the API validates everything again.
 */

const id = z.uuid();
const SIGNED_OUT = "Please sign in again to carry on.";

function optional(form: FormData, name: string): string | null {
  const value = field(form, name).trim();
  return value === "" ? null : value;
}

// ---------------------------------------------------------------- addresses

const addressSchema = z.object({
  label: z.string().max(40).nullable(),
  full_name: z.string().min(1).max(120),
  phone: z.string().regex(/^(\+91)?[6-9][0-9]{9}$/),
  line1: z.string().min(1).max(200),
  line2: z.string().max(200).nullable(),
  landmark: z.string().max(120).nullable(),
  city: z.string().min(1).max(100),
  state_code: z.string().regex(/^[0-9]{2}$/),
  postal_code: z.string().regex(/^[1-9][0-9]{5}$/),
  country_code: z.literal("IN"),
  delivery_instructions: z.string().max(500).nullable(),
  default_shipping: z.boolean(),
  default_billing: z.boolean(),
});

type AddressBody = z.infer<typeof addressSchema>;

export async function saveAddress(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const api = await customerApiOrNull();
  if (api === null) return rejected(previous, SIGNED_OUT);
  const parsed = addressSchema.safeParse({
    label: optional(form, "label"),
    full_name: field(form, "full_name").trim(),
    phone: field(form, "phone").replaceAll(/\s/g, ""),
    line1: field(form, "line1").trim(),
    line2: optional(form, "line2"),
    landmark: optional(form, "landmark"),
    city: field(form, "city").trim(),
    state_code: field(form, "state_code"),
    postal_code: field(form, "postal_code").trim(),
    country_code: "IN",
    delivery_instructions: optional(form, "delivery_instructions"),
    default_shipping: form.get("default_shipping") === "on",
    default_billing: form.get("default_billing") === "on",
  });
  if (!parsed.success) {
    return rejected(
      previous,
      "Check the address: a 10-digit mobile number, a 6-digit PIN code and a state are needed.",
    );
  }
  const addressId = field(form, "address_id");
  const result =
    addressId === ""
      ? await reach(api.POST("/account/addresses", { body: parsed.data }))
      : id.safeParse(addressId).success
        ? await reach(
            api.PUT("/account/addresses/{address_id}", {
              params: { path: { address_id: addressId } },
              body: parsed.data,
            }),
          )
        : undefined;
  if (result?.data === undefined) return failed(previous, result?.error);
  revalidatePath("/account/addresses");
  redirect("/account/addresses");
}

function asBody(address: SavedAddress, changes: Partial<AddressBody>): AddressBody {
  return {
    label: address.label,
    full_name: address.full_name,
    phone: address.phone,
    line1: address.line1,
    line2: address.line2,
    landmark: address.landmark,
    city: address.city,
    state_code: address.state_code ?? "",
    postal_code: address.postal_code,
    country_code: "IN",
    delivery_instructions: address.delivery_instructions,
    default_shipping: address.default_shipping,
    default_billing: address.default_billing,
    ...changes,
  };
}

export async function makeDefaultAddress(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const api = await customerApiOrNull();
  const addressId = id.safeParse(field(form, "address_id"));
  if (api === null || !addressId.success) return;
  const listed = (await reach(api.GET("/account/addresses")))?.data ?? [];
  const address = listed.find((candidate) => candidate.id === addressId.data);
  if (address?.state_code === null || address === undefined) return;
  await reach(
    api.PUT("/account/addresses/{address_id}", {
      params: { path: { address_id: address.id } },
      body: asBody(address, { default_shipping: true, default_billing: true }),
    }),
  );
  revalidatePath("/account/addresses");
}

export async function removeAddress(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const api = await customerApiOrNull();
  const addressId = id.safeParse(field(form, "address_id"));
  if (api === null || !addressId.success) return;
  await reach(
    api.DELETE("/account/addresses/{address_id}", {
      params: { path: { address_id: addressId.data } },
    }),
  );
  revalidatePath("/account/addresses");
}

// ---------------------------------------------------------------- wishlist

export async function removeFromWishlist(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const api = await customerApiOrNull();
  const productId = id.safeParse(field(form, "product_id"));
  if (api === null || !productId.success) return;
  await reach(
    api.DELETE("/account/wishlist/{product_id}", {
      params: { path: { product_id: productId.data } },
    }),
  );
  revalidatePath("/account/wishlist");
}

/** From a product page: save or unsave, then re-render that page for this visitor. */
export async function setWishlisted(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const api = await customerApiOrNull();
  const productId = id.safeParse(field(form, "product_id"));
  if (api === null || !productId.success) return;
  const params = { path: { product_id: productId.data } };
  await reach(
    field(form, "save") === "yes"
      ? api.PUT("/account/wishlist/{product_id}", { params })
      : api.DELETE("/account/wishlist/{product_id}", { params }),
  );
  refresh();
}

// ---------------------------------------------------------------- designs

export async function deleteDesign(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const owner = await currentOwner(false);
  const designId = id.safeParse(field(form, "design_id"));
  if (owner?.signedIn !== true || !designId.success) return;
  await reach(
    ownerApi(owner).DELETE("/customization/designs/{design_id}", {
      params: { path: { design_id: designId.data } },
    }),
  );
  revalidatePath("/account/designs");
}

// ---------------------------------------------------------------- reviews

const reviewSchema = z.object({
  rating: z.coerce.number().int().min(1).max(5),
  title: z.string().trim().min(1).max(120),
  body: z.string().trim().min(10).max(5000),
});

export async function saveReview(previous: FormState, form: FormData): Promise<FormState> {
  if (!(await verifyCsrf(authConfig, form))) return rejected(previous, STALE_FORM);
  const api = await customerApiOrNull();
  if (api === null) return rejected(previous, SIGNED_OUT);
  const parsed = reviewSchema.safeParse({
    rating: field(form, "rating"),
    title: field(form, "title"),
    body: field(form, "body"),
  });
  if (!parsed.success) {
    return rejected(previous, "Choose a rating and write a title and at least a sentence.");
  }
  const reviewId = id.safeParse(field(form, "review_id"));
  const productId = id.safeParse(field(form, "product_id"));
  const result = reviewId.success
    ? await reach(
        api.PUT("/account/reviews/{review_id}", {
          params: { path: { review_id: reviewId.data } },
          body: parsed.data,
        }),
      )
    : productId.success
      ? await reach(
          api.POST("/account/reviews", { body: { ...parsed.data, product_id: productId.data } }),
        )
      : undefined;
  if (result?.response.ok !== true) return failed(previous, result?.error);
  revalidatePath("/account/reviews");
  redirect("/account/reviews?saved=1");
}

export async function deleteReview(form: FormData): Promise<void> {
  if (!(await verifyCsrf(authConfig, form))) return;
  const api = await customerApiOrNull();
  const reviewId = id.safeParse(field(form, "review_id"));
  if (api === null || !reviewId.success) return;
  await reach(
    api.DELETE("/account/reviews/{review_id}", {
      params: { path: { review_id: reviewId.data } },
    }),
  );
  revalidatePath("/account/reviews");
}
