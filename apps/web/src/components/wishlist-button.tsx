import { csrfToken } from "@repo/auth";
import { CsrfField } from "@repo/auth/forms";
import { buttonClassName } from "@repo/ui";
import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { setWishlisted } from "@/app/account/manage-actions";
import { customerApiOrNull } from "@/lib/account";
import { authConfig } from "@/lib/auth";
import { storefrontHref } from "@/lib/routes";

const CLASS = buttonClassName({ variant: "ghost" });

/** Per visitor, so streamed into the cached product page. */
async function Toggle({
  productId,
  path,
}: {
  readonly productId: string;
  readonly path: string;
}): Promise<ReactNode> {
  const api = await customerApiOrNull();
  if (api === null) {
    return (
      <Link
        href={storefrontHref(`/account/login?next=${encodeURIComponent(path)}`)}
        className={CLASS}
      >
        Save to wishlist
      </Link>
    );
  }
  const state = await api.GET("/account/wishlist/{product_id}", {
    params: { path: { product_id: productId } },
  });
  if (state.data === undefined) return null;
  const saved = state.data.saved;
  return (
    <form action={setWishlisted}>
      <CsrfField token={await csrfToken(authConfig)} />
      <input type="hidden" name="product_id" value={productId} />
      <input type="hidden" name="save" value={saved ? "no" : "yes"} />
      <button type="submit" className={CLASS} aria-pressed={saved}>
        {saved ? "Saved to wishlist" : "Save to wishlist"}
      </button>
    </form>
  );
}

export function WishlistButton(props: {
  readonly productId: string;
  readonly path: string;
}): ReactNode {
  return (
    <Suspense fallback={null}>
      <Toggle {...props} />
    </Suspense>
  );
}
