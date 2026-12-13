import type { Route } from "next";
import type { ReactNode } from "react";

import { NavLink } from "@/components/nav-link";
import { env } from "@/env";
import { adminProfile, can } from "@/lib/admin-api";

interface Section {
  readonly href: Route;
  readonly label: string;
  readonly permission: string | null;
}

const SECTIONS: readonly Section[] = [
  { href: "/", label: "Dashboard", permission: null },
  { href: "/catalog/products", label: "Products", permission: "products:read" },
  { href: "/catalog/categories", label: "Categories", permission: "categories:read" },
  { href: "/catalog/attributes", label: "Attributes", permission: "attributes:read" },
  { href: "/orders", label: "Orders", permission: "orders:read" },
  { href: "/designs", label: "Designs", permission: "designs:read" },
  { href: "/refunds", label: "Refunds", permission: "refunds:approve" },
  { href: "/inventory", label: "Inventory", permission: "inventory:read" },
  { href: "/customers", label: "Customers", permission: "customers:read" },
  { href: "/marketing", label: "Marketing", permission: null },
  { href: "/content", label: "Content", permission: null },
  { href: "/reviews", label: "Reviews", permission: "reviews:moderate" },
  { href: "/settings", label: "Settings", permission: "settings:read" },
  { href: "/staff", label: "Staff", permission: "admin_users:read" },
  { href: "/audit", label: "Audit log", permission: "audit_log:read" },
  { href: "/account", label: "Account", permission: null },
];

// Hubs are offered when the admin can open at least one area inside them.
const HUBS: Readonly<Record<string, readonly string[]>> = {
  "/marketing": [
    "homepage:manage",
    "banners:manage",
    "collections:manage",
    "coupons:manage",
    "gift_cards:manage",
    "newsletter:manage",
  ],
  "/content": ["cms:manage", "journal:manage", "redirects:manage"],
};

/** Signed-in shell: only the sections this admin may open are offered. */
export default async function AppLayout({
  children,
}: Readonly<{ children: ReactNode }>): Promise<ReactNode> {
  const profile = await adminProfile();
  const sections = SECTIONS.filter((s) => {
    const hub = HUBS[s.href];
    if (hub !== undefined) return hub.some((permission) => can(profile, permission));
    return s.permission === null || can(profile, s.permission);
  });
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-8 gap-y-2 px-6 py-3">
          <p className="label-caps">{env.BRAND_NAME} Admin</p>
          <nav aria-label="Admin sections">
            <ul className="flex flex-wrap gap-x-6">
              {sections.map((section) => (
                <li key={section.href}>
                  <NavLink href={section.href}>{section.label}</NavLink>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </header>
      {children}
    </div>
  );
}
