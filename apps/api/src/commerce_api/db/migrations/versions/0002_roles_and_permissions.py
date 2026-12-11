"""Reference data: permissions and the default system roles (editable by Super Admin).

Frozen literal copy of `commerce_api.authz.permissions` at the time of writing; a test checks
that code and database agree. Later permission changes ship as new data migrations.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("dashboard:read", "View the admin dashboard"),
    ("reports:read", "View sales, product and customer reports"),
    ("reports:export", "Export reports"),
    ("products:read", "View products and variants"),
    ("products:create", "Create products and variants"),
    ("products:update", "Edit products and variants"),
    ("products:delete", "Delete products and variants"),
    ("products:publish", "Publish, schedule and unpublish products"),
    ("categories:read", "View categories"),
    ("categories:manage", "Create, edit, reorder and delete categories"),
    ("attributes:read", "View attributes and their values"),
    ("attributes:manage", "Create and edit attributes and their values"),
    ("pricing:update", "Change prices and compare-at prices"),
    ("media:upload", "Upload product media"),
    ("media:delete", "Delete product media"),
    ("customization:read", "View customisation templates and options"),
    ("customization:manage", "Edit customisation templates, options and modifiers"),
    ("inventory:read", "View stock levels and movements"),
    ("inventory:adjust", "Record stock receipts and adjustments"),
    ("inventory:configure", "Set low-stock thresholds and raw materials"),
    ("suppliers:read", "View suppliers"),
    ("suppliers:manage", "Create and edit suppliers"),
    ("orders:read", "View orders"),
    ("orders:update_status", "Move orders through fulfilment states"),
    ("orders:cancel", "Cancel orders"),
    ("orders:export", "Export orders and print-ready files"),
    ("orders:invoice", "Generate and download invoices"),
    ("shipping:manage", "Create shipments and labels"),
    ("returns:manage", "Process returns"),
    ("designs:read", "View customer designs and proofs"),
    ("designs:review", "Approve or reject designs and message customers about them"),
    ("payments:read", "View payments"),
    ("refunds:initiate", "Request a refund"),
    ("refunds:approve", "Approve or reject refund requests"),
    ("customers:read", "View customer profiles and history"),
    ("customers:update", "Edit customer profiles"),
    ("customers:notes", "Add internal notes to customers"),
    ("customers:block", "Block and unblock customers"),
    ("coupons:manage", "Create and edit coupons"),
    ("gift_cards:manage", "Issue and manage gift cards"),
    ("collections:manage", "Curate collections"),
    ("banners:manage", "Manage banners and the announcement bar"),
    ("homepage:manage", "Edit homepage sections"),
    ("newsletter:manage", "Manage newsletter subscribers and sends"),
    ("cms:manage", "Create and edit CMS pages and FAQs"),
    ("journal:manage", "Write and publish journal posts"),
    ("seo:manage", "Edit SEO fields and sitemap controls"),
    ("redirects:manage", "Manage URL redirects"),
    ("reviews:moderate", "Approve or reject product reviews"),
    ("settings:read", "View store settings"),
    ("settings:update", "Edit store, shipping and email settings"),
    ("settings:payments", "Configure payment providers"),
    ("taxes:manage", "Configure taxes and GST"),
    ("admin_users:read", "View admin users"),
    ("admin_users:manage", "Invite, edit and deactivate admin users"),
    ("roles:manage", "Edit roles and the permission matrix"),
    ("sessions:manage", "View and revoke admin sessions"),
    ("audit_log:read", "View the audit log"),
    ("audit_log:export", "Export the audit log"),
)

ROLES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "super_admin",
        "Super Admin",
        "Everything, including roles, permissions, payment settings and admin users.",
        (
            "admin_users:manage",
            "admin_users:read",
            "attributes:manage",
            "attributes:read",
            "audit_log:export",
            "audit_log:read",
            "banners:manage",
            "categories:manage",
            "categories:read",
            "cms:manage",
            "collections:manage",
            "coupons:manage",
            "customers:block",
            "customers:notes",
            "customers:read",
            "customers:update",
            "customization:manage",
            "customization:read",
            "dashboard:read",
            "designs:read",
            "designs:review",
            "gift_cards:manage",
            "homepage:manage",
            "inventory:adjust",
            "inventory:configure",
            "inventory:read",
            "journal:manage",
            "media:delete",
            "media:upload",
            "newsletter:manage",
            "orders:cancel",
            "orders:export",
            "orders:invoice",
            "orders:read",
            "orders:update_status",
            "payments:read",
            "pricing:update",
            "products:create",
            "products:delete",
            "products:publish",
            "products:read",
            "products:update",
            "redirects:manage",
            "refunds:approve",
            "refunds:initiate",
            "reports:export",
            "reports:read",
            "returns:manage",
            "reviews:moderate",
            "roles:manage",
            "seo:manage",
            "sessions:manage",
            "settings:payments",
            "settings:read",
            "settings:update",
            "shipping:manage",
            "suppliers:manage",
            "suppliers:read",
            "taxes:manage",
        ),
    ),
    (
        "store_manager",
        "Admin / Store Manager",
        "All store operations except role management, admin users and payment keys.",
        (
            "admin_users:read",
            "attributes:manage",
            "attributes:read",
            "audit_log:export",
            "audit_log:read",
            "banners:manage",
            "categories:manage",
            "categories:read",
            "cms:manage",
            "collections:manage",
            "coupons:manage",
            "customers:block",
            "customers:notes",
            "customers:read",
            "customers:update",
            "customization:manage",
            "customization:read",
            "dashboard:read",
            "designs:read",
            "designs:review",
            "gift_cards:manage",
            "homepage:manage",
            "inventory:adjust",
            "inventory:configure",
            "inventory:read",
            "journal:manage",
            "media:delete",
            "media:upload",
            "newsletter:manage",
            "orders:cancel",
            "orders:export",
            "orders:invoice",
            "orders:read",
            "orders:update_status",
            "payments:read",
            "pricing:update",
            "products:create",
            "products:delete",
            "products:publish",
            "products:read",
            "products:update",
            "redirects:manage",
            "refunds:approve",
            "refunds:initiate",
            "reports:export",
            "reports:read",
            "returns:manage",
            "reviews:moderate",
            "seo:manage",
            "sessions:manage",
            "settings:read",
            "settings:update",
            "shipping:manage",
            "suppliers:manage",
            "suppliers:read",
            "taxes:manage",
        ),
    ),
    (
        "catalog_manager",
        "Catalog Manager",
        "Products, categories, attributes, variants, customisation options, media and pricing.",
        (
            "attributes:manage",
            "attributes:read",
            "categories:manage",
            "categories:read",
            "customization:manage",
            "customization:read",
            "dashboard:read",
            "inventory:read",
            "media:delete",
            "media:upload",
            "pricing:update",
            "products:create",
            "products:delete",
            "products:publish",
            "products:read",
            "products:update",
        ),
    ),
    (
        "inventory_manager",
        "Inventory Manager",
        "Stock levels, stock movements, low-stock alerts, raw materials and suppliers.",
        (
            "dashboard:read",
            "inventory:adjust",
            "inventory:configure",
            "inventory:read",
            "products:read",
            "suppliers:manage",
            "suppliers:read",
        ),
    ),
    (
        "order_manager",
        "Order Manager / Fulfilment",
        "Orders, status changes, shipping, invoices and returns.",
        (
            "customers:read",
            "dashboard:read",
            "designs:read",
            "inventory:read",
            "orders:cancel",
            "orders:export",
            "orders:invoice",
            "orders:read",
            "orders:update_status",
            "products:read",
            "returns:manage",
            "shipping:manage",
        ),
    ),
    (
        "design_reviewer",
        "Design Reviewer",
        "Approves or rejects customisation proofs and messages customers about design issues.",
        ("customers:read", "designs:read", "designs:review", "orders:read", "products:read"),
    ),
    (
        "customer_support",
        "Customer Support",
        "Views customers and orders, adds notes, initiates (but cannot approve) refunds.",
        (
            "customers:notes",
            "customers:read",
            "designs:read",
            "orders:read",
            "payments:read",
            "products:read",
            "refunds:initiate",
        ),
    ),
    (
        "marketing_manager",
        "Marketing / SEO Manager",
        "Banners, homepage, collections, coupons, CMS pages, journal, SEO and redirects.",
        (
            "banners:manage",
            "categories:read",
            "cms:manage",
            "collections:manage",
            "coupons:manage",
            "dashboard:read",
            "gift_cards:manage",
            "homepage:manage",
            "journal:manage",
            "newsletter:manage",
            "products:read",
            "redirects:manage",
            "reviews:moderate",
            "seo:manage",
        ),
    ),
    (
        "finance",
        "Finance",
        "Payments, refund approval, reports, taxes and exports.",
        (
            "dashboard:read",
            "orders:export",
            "orders:invoice",
            "orders:read",
            "payments:read",
            "refunds:approve",
            "reports:export",
            "reports:read",
            "taxes:manage",
        ),
    ),
    (
        "viewer",
        "Viewer / Analyst",
        "Read-only dashboards and reports. No customer, payment or audit data (PII).",
        (
            "attributes:read",
            "categories:read",
            "dashboard:read",
            "inventory:read",
            "products:read",
            "reports:read",
        ),
    ),
)


permissions_table = sa.table(
    "permissions", sa.column("key", sa.String), sa.column("description", sa.String)
)
roles_table = sa.table(
    "roles",
    sa.column("key", sa.String),
    sa.column("name", sa.String),
    sa.column("description", sa.String),
    sa.column("is_system", sa.Boolean),
)


def upgrade() -> None:
    op.bulk_insert(
        permissions_table, [{"key": key, "description": text} for key, text in PERMISSIONS]
    )
    op.bulk_insert(
        roles_table,
        [
            {"key": key, "name": name, "description": text, "is_system": True}
            for key, name, text, _ in ROLES
        ],
    )
    connection = op.get_bind()
    grant = sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r JOIN permissions p ON p.key = ANY(:keys) "
        "WHERE r.key = :role"
    )
    for key, _, _, permission_keys in ROLES:
        connection.execute(grant, {"role": key, "keys": list(permission_keys)})


def downgrade() -> None:
    connection = op.get_bind()
    role_keys = [key for key, _, _, _ in ROLES]
    permission_keys = [key for key, _ in PERMISSIONS]
    connection.execute(sa.text("DELETE FROM roles WHERE key = ANY(:keys)"), {"keys": role_keys})
    connection.execute(
        sa.text("DELETE FROM permissions WHERE key = ANY(:keys)"), {"keys": permission_keys}
    )
