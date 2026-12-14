import { connection } from "next/server";
import type { ReactNode } from "react";

import { ProductCollage, type CollagePiece } from "@/components/product-collage";
import { getCategoryPage, getNavigation } from "@/lib/catalog";
import { money } from "@/lib/format";
import { apiQuery, parseListing } from "@/lib/listing";
import { storefrontHref } from "@/lib/routes";

const FIRST_PAGE = apiQuery(parseListing({}));
const PIECES = 6;

/** A mix across the collections: the first piece of each, then the second, and so on. */
export async function HeroCollage(): Promise<ReactNode> {
  await connection();
  const nav = await getNavigation();
  const pages = await Promise.all(
    nav.categories
      .filter((category) => category.parent_id === null)
      .map((category) => getCategoryPage(category.slug, FIRST_PAGE)),
  );
  const lists = pages.map((page) => (page?.products ?? []).filter((card) => card.image !== null));
  const pieces: CollagePiece[] = [];
  for (let round = 0; pieces.length < PIECES; round += 1) {
    const before = pieces.length;
    for (const list of lists) {
      const card = list[round];
      if (card === undefined || card.image === null || pieces.length >= PIECES) continue;
      pieces.push({
        id: card.id,
        name: card.name,
        price: money(card.price_minor, card.currency),
        href: storefrontHref(card.path),
        image: { url: card.image.url, width: card.image.width, height: card.image.height },
      });
    }
    if (pieces.length === before) break;
  }
  if (pieces.length < 2) return null;
  return <ProductCollage pieces={pieces} />;
}
