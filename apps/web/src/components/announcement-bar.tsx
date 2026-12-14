import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { getCategoryPage, getNavigation, type ProductCard } from "@/lib/catalog";
import { getLiveStorefront } from "@/lib/content";
import { FREE_DELIVERY_OVER_MINOR } from "@/lib/delivery";
import { money } from "@/lib/format";
import { apiQuery, parseListing } from "@/lib/listing";
import { storefrontHref } from "@/lib/routes";

const FIRST_PAGE = apiQuery(parseListing({}));

interface Item {
  readonly key: string;
  readonly text: string;
  readonly href?: ReturnType<typeof storefrontHref>;
}

/** Pieces marked down (a compare-at price above the price), from each category's first page. */
async function saleItems(): Promise<Item[]> {
  const nav = await getNavigation();
  const pages = await Promise.all(
    nav.categories
      .filter((category) => category.parent_id === null)
      .map((category) => getCategoryPage(category.slug, FIRST_PAGE)),
  );
  return pages
    .flatMap((page) => page?.products ?? [])
    .filter(
      (card): card is ProductCard & { compare_at_price_minor: number } =>
        card.compare_at_price_minor !== null && card.compare_at_price_minor > card.price_minor,
    )
    .map((card) => {
      const off = Math.round(
        ((card.compare_at_price_minor - card.price_minor) / card.compare_at_price_minor) * 100,
      );
      return {
        key: card.id,
        text: `Sale: ${card.name}, now ${money(card.price_minor, card.currency)}, ${String(off)}% off`,
        href: storefrontHref(card.path),
      };
    });
}

function Entry({ item }: { readonly item: Item }): ReactNode {
  return (
    <li className="flex shrink-0 items-center gap-6 pr-6">
      {item.href === undefined ? (
        <span>{item.text}</span>
      ) : (
        <Link href={item.href} className="text-current no-underline hover:underline">
          {item.text}
        </Link>
      )}
      <span aria-hidden="true">✦</span>
    </li>
  );
}

/**
 * A running ribbon of offers: free delivery, the live announcement and every piece on sale.
 * Hover, keyboard focus or the pause switch stops it; the copy that makes the loop seamless
 * is inert, so screen readers and the tab order meet each offer once.
 */
async function Ticker(): Promise<ReactNode> {
  await connection();
  const [sales, storefront] = await Promise.all([saleItems(), getLiveStorefront()]);
  const banner = storefront.announcements[0];
  const items: Item[] = [
    {
      key: "delivery",
      text: `Free delivery on orders over ${money(FREE_DELIVERY_OVER_MINOR, "INR")}`,
    },
    ...(banner === undefined ? [] : [{ key: "announcement", text: banner.title }]),
    ...sales,
  ];
  return (
    <aside
      aria-label="Offers"
      className="ui-marquee relative flex items-center bg-primary text-xs font-medium text-on-primary [--marquee-duration:45s]"
    >
      <div className="ui-marquee-track py-1">
        <ul className="flex shrink-0">
          {items.map((item) => (
            <Entry key={item.key} item={item} />
          ))}
        </ul>
        <ul aria-hidden="true" inert className="flex shrink-0">
          {items.map((item) => (
            <Entry key={item.key} item={item} />
          ))}
        </ul>
      </div>
      <label className="group absolute inset-y-0 right-0 flex cursor-pointer items-center bg-primary pr-3 pl-4 shadow-[-1rem_0_1rem_var(--color-primary)]">
        <input type="checkbox" className="ui-marquee-pause peer sr-only" />
        <span className="sr-only">Pause the offers</span>
        <span
          aria-hidden="true"
          className="grid size-4 place-items-center rounded-full border border-current text-[0.5rem] peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-current"
        >
          <span className="group-has-checked:hidden">❚❚</span>
          <span className="hidden group-has-checked:inline">▶</span>
        </span>
      </label>
    </aside>
  );
}

export function AnnouncementBar(): ReactNode {
  return (
    <Suspense fallback={null}>
      <Ticker />
    </Suspense>
  );
}
