import { Button, Checkbox, Input, Select } from "@repo/ui";
import Link from "next/link";
import type { ReactNode } from "react";

import type { CategoryPage } from "@/lib/catalog";
import { listingHref, SORTS, type Listing } from "@/lib/listing";
import { storefrontHref } from "@/lib/routes";

/**
 * Filters and sorting as a plain GET form: works without JavaScript, every state is a
 * shareable URL, and the browser's own controls give keyboard and screen-reader support.
 */

interface FiltersProps {
  readonly page: CategoryPage;
  readonly listing: Listing;
}

const SORT_OPTIONS = Object.entries(SORTS).map(([value, label]) => ({ value, label }));

function rupees(minor: number): number {
  return Math.floor(minor / 100);
}

function FiltersForm({ page, listing }: FiltersProps): ReactNode {
  const selected = new Set(listing.filters);
  const bounds = page.price_bounds;
  return (
    <form action={page.category.path} method="get" className="flex flex-col gap-8">
      <Select label="Sort by" name="sort" options={SORT_OPTIONS} defaultValue={listing.sort} />
      {page.facets.map((facet) => (
        <fieldset key={facet.code} className="flex flex-col gap-1">
          <legend className="label-caps mb-2 text-fg-muted">{facet.name}</legend>
          {facet.values.map((value) => {
            const code = `${facet.code}:${value.code}`;
            return (
              <Checkbox
                key={code}
                name="f"
                value={code}
                defaultChecked={selected.has(code)}
                label={`${value.label} (${String(value.count)})`}
              />
            );
          })}
        </fieldset>
      ))}
      {bounds === null || bounds.min_minor === bounds.max_minor ? null : (
        <fieldset className="flex flex-col gap-3">
          <legend className="label-caps mb-2 text-fg-muted">Price (₹)</legend>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Minimum"
              type="number"
              name="min"
              inputMode="numeric"
              min={0}
              step={1}
              placeholder={String(rupees(bounds.min_minor))}
              defaultValue={listing.min ?? undefined}
            />
            <Input
              label="Maximum"
              type="number"
              name="max"
              inputMode="numeric"
              min={0}
              step={1}
              placeholder={String(Math.ceil(bounds.max_minor / 100))}
              defaultValue={listing.max ?? undefined}
            />
          </div>
        </fieldset>
      )}
      <Checkbox
        name="custom"
        value="1"
        defaultChecked={listing.customizable}
        label="Can be personalised"
      />
      <Button type="submit" fullWidth>
        Apply
      </Button>
    </form>
  );
}

/** A sidebar on large screens; a disclosure above the grid on small ones. */
export function ListingFilters(props: FiltersProps): ReactNode {
  return (
    <>
      <details className="border-y border-border lg:hidden">
        <summary className="label-caps flex min-h-11 cursor-pointer items-center">
          Filter and sort
        </summary>
        <div className="pt-2 pb-6">
          <FiltersForm {...props} />
        </div>
      </details>
      <div className="hidden lg:block">
        <FiltersForm {...props} />
      </div>
    </>
  );
}

/** The active filters, each a link that removes it, plus "clear all". */
export function ActiveFilters({ page, listing }: FiltersProps): ReactNode {
  const labels = new Map<string, string>();
  for (const facet of page.facets) {
    for (const value of facet.values) labels.set(`${facet.code}:${value.code}`, value.label);
  }
  const path = page.category.path;
  const chips: { key: string; label: string; href: string }[] = [
    ...listing.filters.map((code) => ({
      key: code,
      label: labels.get(code) ?? code,
      href: listingHref(path, listing, {
        filters: listing.filters.filter((other) => other !== code),
      }),
    })),
    ...(listing.min === null
      ? []
      : [
          {
            key: "min",
            label: `From ₹${String(listing.min)}`,
            href: listingHref(path, listing, { min: null }),
          },
        ]),
    ...(listing.max === null
      ? []
      : [
          {
            key: "max",
            label: `Up to ₹${String(listing.max)}`,
            href: listingHref(path, listing, { max: null }),
          },
        ]),
    ...(listing.customizable
      ? [
          {
            key: "custom",
            label: "Can be personalised",
            href: listingHref(path, listing, { customizable: false }),
          },
        ]
      : []),
  ];
  if (chips.length === 0) return null;
  return (
    <nav aria-label="Active filters">
      <ul className="flex flex-wrap items-center gap-2">
        {chips.map((chip) => (
          <li key={chip.key}>
            <Link
              href={storefrontHref(chip.href)}
              className="inline-flex min-h-11 items-center gap-2 border border-border px-4 text-sm text-fg no-underline"
            >
              {chip.label}
              <span aria-hidden="true">×</span>
              <span className="sr-only">(remove filter)</span>
            </Link>
          </li>
        ))}
        <li>
          <Link
            href={storefrontHref(
              listingHref(path, listing, {
                filters: [],
                min: null,
                max: null,
                customizable: false,
              }),
            )}
            className="inline-flex min-h-11 items-center px-2 text-sm"
          >
            Clear all
          </Link>
        </li>
      </ul>
    </nav>
  );
}
