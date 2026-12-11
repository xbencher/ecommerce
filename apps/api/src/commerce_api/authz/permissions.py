"""Permission catalog and the default role bundles.

Permissions are defined in code because the backend enforces them by key
(`require_permission("refunds:approve")`, CP-3). They are seeded by migration; adding one means
adding it here *and* in a new data migration (a test checks the two agree). Roles are bundles of
permissions; the seeded system roles below are editable by a Super Admin at runtime.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class PermissionDef:
    key: str
    description: str


@dataclass(frozen=True, slots=True)
class RoleDef:
    key: str
    name: str
    description: str
    permissions: frozenset[str]


PERMISSIONS: Final[tuple[PermissionDef, ...]] = (
    PermissionDef("dashboard:read", "View the admin dashboard"),
    PermissionDef("reports:read", "View sales, product and customer reports"),
    PermissionDef("reports:export", "Export reports"),
    # Catalog
    PermissionDef("products:read", "View products and variants"),
    PermissionDef("products:create", "Create products and variants"),
    PermissionDef("products:update", "Edit products and variants"),
    PermissionDef("products:delete", "Delete products and variants"),
    PermissionDef("products:publish", "Publish, schedule and unpublish products"),
    PermissionDef("categories:read", "View categories"),
    PermissionDef("categories:manage", "Create, edit, reorder and delete categories"),
    PermissionDef("attributes:read", "View attributes and their values"),
    PermissionDef("attributes:manage", "Create and edit attributes and their values"),
    PermissionDef("pricing:update", "Change prices and compare-at prices"),
    PermissionDef("media:upload", "Upload product media"),
    PermissionDef("media:delete", "Delete product media"),
    PermissionDef("customization:read", "View customisation templates and options"),
    PermissionDef("customization:manage", "Edit customisation templates, options and modifiers"),
    # Inventory
    PermissionDef("inventory:read", "View stock levels and movements"),
    PermissionDef("inventory:adjust", "Record stock receipts and adjustments"),
    PermissionDef("inventory:configure", "Set low-stock thresholds and raw materials"),
    PermissionDef("suppliers:read", "View suppliers"),
    PermissionDef("suppliers:manage", "Create and edit suppliers"),
    # Orders and fulfilment
    PermissionDef("orders:read", "View orders"),
    PermissionDef("orders:update_status", "Move orders through fulfilment states"),
    PermissionDef("orders:cancel", "Cancel orders"),
    PermissionDef("orders:export", "Export orders and print-ready files"),
    PermissionDef("orders:invoice", "Generate and download invoices"),
    PermissionDef("shipping:manage", "Create shipments and labels"),
    PermissionDef("returns:manage", "Process returns"),
    PermissionDef("designs:read", "View customer designs and proofs"),
    PermissionDef("designs:review", "Approve or reject designs and message customers about them"),
    # Payments
    PermissionDef("payments:read", "View payments"),
    PermissionDef("refunds:initiate", "Request a refund"),
    PermissionDef("refunds:approve", "Approve or reject refund requests"),
    # Customers
    PermissionDef("customers:read", "View customer profiles and history"),
    PermissionDef("customers:update", "Edit customer profiles"),
    PermissionDef("customers:notes", "Add internal notes to customers"),
    PermissionDef("customers:block", "Block and unblock customers"),
    # Marketing and content
    PermissionDef("coupons:manage", "Create and edit coupons"),
    PermissionDef("gift_cards:manage", "Issue and manage gift cards"),
    PermissionDef("collections:manage", "Curate collections"),
    PermissionDef("banners:manage", "Manage banners and the announcement bar"),
    PermissionDef("homepage:manage", "Edit homepage sections"),
    PermissionDef("newsletter:manage", "Manage newsletter subscribers and sends"),
    PermissionDef("cms:manage", "Create and edit CMS pages and FAQs"),
    PermissionDef("journal:manage", "Write and publish journal posts"),
    PermissionDef("seo:manage", "Edit SEO fields and sitemap controls"),
    PermissionDef("redirects:manage", "Manage URL redirects"),
    PermissionDef("reviews:moderate", "Approve or reject product reviews"),
    # Settings and administration
    PermissionDef("settings:read", "View store settings"),
    PermissionDef("settings:update", "Edit store, shipping and email settings"),
    PermissionDef("settings:payments", "Configure payment providers"),
    PermissionDef("taxes:manage", "Configure taxes and GST"),
    PermissionDef("admin_users:read", "View admin users"),
    PermissionDef("admin_users:manage", "Invite, edit and deactivate admin users"),
    PermissionDef("roles:manage", "Edit roles and the permission matrix"),
    PermissionDef("sessions:manage", "View and revoke admin sessions"),
    PermissionDef("audit_log:read", "View the audit log"),
    PermissionDef("audit_log:export", "Export the audit log"),
)

PERMISSION_KEYS: Final[frozenset[str]] = frozenset(p.key for p in PERMISSIONS)


def _keys(*keys: str) -> frozenset[str]:
    unknown = set(keys) - PERMISSION_KEYS
    if unknown:
        msg = f"unknown permission keys: {sorted(unknown)}"
        raise ValueError(msg)
    return frozenset(keys)


def _all_except(excluded: Iterable[str]) -> frozenset[str]:
    return PERMISSION_KEYS - _keys(*excluded)


ROLES: Final[tuple[RoleDef, ...]] = (
    RoleDef(
        "super_admin",
        "Super Admin",
        "Everything, including roles, permissions, payment settings and admin users.",
        PERMISSION_KEYS,
    ),
    RoleDef(
        "store_manager",
        "Admin / Store Manager",
        "All store operations except role management, admin users and payment keys.",
        _all_except(["roles:manage", "admin_users:manage", "settings:payments"]),
    ),
    RoleDef(
        "catalog_manager",
        "Catalog Manager",
        "Products, categories, attributes, variants, customisation options, media and pricing.",
        _keys(
            "dashboard:read",
            "products:read",
            "products:create",
            "products:update",
            "products:delete",
            "products:publish",
            "categories:read",
            "categories:manage",
            "attributes:read",
            "attributes:manage",
            "pricing:update",
            "media:upload",
            "media:delete",
            "customization:read",
            "customization:manage",
            "inventory:read",
        ),
    ),
    RoleDef(
        "inventory_manager",
        "Inventory Manager",
        "Stock levels, stock movements, low-stock alerts, raw materials and suppliers.",
        _keys(
            "dashboard:read",
            "products:read",
            "inventory:read",
            "inventory:adjust",
            "inventory:configure",
            "suppliers:read",
            "suppliers:manage",
        ),
    ),
    RoleDef(
        "order_manager",
        "Order Manager / Fulfilment",
        "Orders, status changes, shipping, invoices and returns.",
        _keys(
            "dashboard:read",
            "orders:read",
            "orders:update_status",
            "orders:cancel",
            "orders:export",
            "orders:invoice",
            "shipping:manage",
            "returns:manage",
            "designs:read",
            "customers:read",
            "products:read",
            "inventory:read",
        ),
    ),
    RoleDef(
        "design_reviewer",
        "Design Reviewer",
        "Approves or rejects customisation proofs and messages customers about design issues.",
        _keys("designs:read", "designs:review", "orders:read", "customers:read", "products:read"),
    ),
    RoleDef(
        "customer_support",
        "Customer Support",
        "Views customers and orders, adds notes, initiates (but cannot approve) refunds.",
        _keys(
            "customers:read",
            "customers:notes",
            "orders:read",
            "designs:read",
            "payments:read",
            "refunds:initiate",
            "products:read",
        ),
    ),
    RoleDef(
        "marketing_manager",
        "Marketing / SEO Manager",
        "Banners, homepage, collections, coupons, CMS pages, journal, SEO and redirects.",
        _keys(
            "dashboard:read",
            "products:read",
            "categories:read",
            "coupons:manage",
            "gift_cards:manage",
            "collections:manage",
            "banners:manage",
            "homepage:manage",
            "newsletter:manage",
            "cms:manage",
            "journal:manage",
            "seo:manage",
            "redirects:manage",
            "reviews:moderate",
        ),
    ),
    RoleDef(
        "finance",
        "Finance",
        "Payments, refund approval, reports, taxes and exports.",
        _keys(
            "dashboard:read",
            "reports:read",
            "reports:export",
            "payments:read",
            "refunds:approve",
            "orders:read",
            "orders:export",
            "orders:invoice",
            "taxes:manage",
        ),
    ),
    RoleDef(
        "viewer",
        "Viewer / Analyst",
        "Read-only dashboards and reports. No customer, payment or audit data (PII).",
        _keys(
            "dashboard:read",
            "reports:read",
            "products:read",
            "categories:read",
            "attributes:read",
            "inventory:read",
        ),
    ),
)
