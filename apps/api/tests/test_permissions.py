import re

import pytest

from commerce_api.authz.permissions import PERMISSION_KEYS, PERMISSIONS, ROLES

ROLE = {role.key: role for role in ROLES}


def test_permission_keys_are_unique_and_well_formed() -> None:
    assert len(PERMISSION_KEYS) == len(PERMISSIONS)
    for permission in PERMISSIONS:
        assert re.fullmatch(r"[a-z_]+(:[a-z_]+)+", permission.key), permission.key


def test_the_ten_roles_from_the_spec_exist() -> None:
    assert set(ROLE) == {
        "super_admin",
        "store_manager",
        "catalog_manager",
        "inventory_manager",
        "order_manager",
        "design_reviewer",
        "customer_support",
        "marketing_manager",
        "finance",
        "viewer",
    }


def test_super_admin_has_everything() -> None:
    assert ROLE["super_admin"].permissions == PERMISSION_KEYS


@pytest.mark.parametrize("key", ["roles:manage", "admin_users:manage", "settings:payments"])
def test_store_manager_cannot_manage_roles_users_or_payment_keys(key: str) -> None:
    assert key not in ROLE["store_manager"].permissions


def test_refunds_need_two_different_roles() -> None:
    support = ROLE["customer_support"].permissions
    finance = ROLE["finance"].permissions
    assert "refunds:initiate" in support
    assert "refunds:approve" not in support
    assert "refunds:approve" in finance
    assert "refunds:initiate" not in finance


def test_viewer_is_read_only_without_pii() -> None:
    viewer = ROLE["viewer"].permissions
    assert all(key.endswith(":read") for key in viewer)
    assert not viewer & {"customers:read", "orders:read", "payments:read", "audit_log:read"}


def test_every_permission_is_granted_to_someone_besides_super_admin() -> None:
    granted = set().union(*(r.permissions for r in ROLES if r.key != "super_admin"))
    # Only role/admin-user/payment-key management is Super Admin exclusive.
    assert PERMISSION_KEYS - granted == {"roles:manage", "admin_users:manage", "settings:payments"}
