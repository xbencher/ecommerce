"use client";

import { cx } from "@repo/ui";
import type { Route } from "next";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

export interface NavLinkProps {
  readonly href: Route;
  readonly children: ReactNode;
}

/** Marks the current section with aria-current so it is announced and styled. */
export function NavLink({ href, children }: NavLinkProps): ReactNode {
  const pathname = usePathname();
  const current = href === "/" ? pathname === "/" : pathname.startsWith(href);
  return (
    <Link
      href={href}
      aria-current={current ? "page" : undefined}
      className={cx(
        "inline-flex min-h-11 items-center border-b border-transparent px-1 text-fg-muted transition-colors hover:text-fg",
        current && "border-fg text-fg",
      )}
    >
      {children}
    </Link>
  );
}
