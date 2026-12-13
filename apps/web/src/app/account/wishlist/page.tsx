import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ProductGrid } from "@/components/product-grid";
import { customerApi, load } from "@/lib/account";
import { authConfig } from "@/lib/auth";

import { AccountShell, ActionButton } from "../account-shell.tsx";
import { removeFromWishlist } from "../manage-actions.ts";

export const metadata: Metadata = { title: "Your wishlist", robots: { index: false } };

export default async function WishlistPage(): Promise<ReactNode> {
  const api = await customerApi("/account/wishlist");
  const { products } = await load("/account/wishlist", api.GET("/account/wishlist"));
  const csrf = await csrfToken(authConfig);
  return (
    <AccountShell
      title="Your wishlist"
      description="Pieces you have saved. Pieces no longer on sale leave the list."
      wide
    >
      {products.length === 0 ? (
        <div className="flex flex-col items-start gap-4">
          <p className="text-fg-muted">Save pieces from their pages to keep them here.</p>
          <Link href="/">Explore the collection</Link>
        </div>
      ) : (
        <>
          <ProductGrid products={products} label="Your wishlist" />
          <section aria-labelledby="remove" className="flex flex-col gap-2">
            <h2 id="remove" className="label-caps text-fg-muted">
              Remove from your wishlist
            </h2>
            <ul className="flex flex-wrap gap-x-6">
              {products.map((product) => (
                <li key={product.id}>
                  <ActionButton
                    action={removeFromWishlist}
                    csrf={csrf}
                    fields={{ product_id: product.id }}
                    label={`Remove ${product.name}`}
                  />
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </AccountShell>
  );
}
