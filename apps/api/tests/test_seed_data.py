"""The demo catalog is valid before it ever reaches a database."""

import re

from commerce_api.db.base import HEX_COLOR_PATTERN, SLUG_PATTERN
from commerce_api.seed.catalog_data import ATTRIBUTES, CATEGORIES, RAW_MATERIALS

VALUES = {a.code: {v[0] for v in a.values} for a in ATTRIBUTES}


def test_four_categories_with_six_products_each() -> None:
    assert [c.slug for c in CATEGORIES] == ["bandanas", "mufflers", "handbags", "t-shirts"]
    assert all(len(c.products) == 6 for c in CATEGORIES)


def test_slugs_and_codes_are_valid_and_unique() -> None:
    slugs = [p.slug for c in CATEGORIES for p in c.products]
    assert len(set(slugs)) == len(slugs)
    assert all(re.fullmatch(SLUG_PATTERN, s) for s in slugs)
    codes = [p.code for c in CATEGORIES for p in c.products]
    assert len(set(codes)) == len(codes)


def test_products_reference_existing_attribute_values() -> None:
    for category in CATEGORIES:
        sizes = VALUES[category.size_attribute]
        assert set(category.size_surcharge_inr) == sizes
        for product in category.products:
            assert set(product.colors) <= VALUES["color"]
            assert set(product.sizes) <= sizes
            assert product.material in VALUES["material"]
            assert product.hardware is None or product.hardware in VALUES["hardware"]


def test_prices_are_positive_and_sales_are_real() -> None:
    for category in CATEGORIES:
        for product in category.products:
            assert product.price_inr > 0
            if product.compare_at_inr is not None:
                assert product.compare_at_inr > product.price_inr


def test_customisation_uses_known_zones_and_materials() -> None:
    raw = {m.code for m in RAW_MATERIALS}
    for category in CATEGORIES:
        spec = category.customization
        zones = {z.id for z in spec.zones}
        assert spec.monogram_zone in zones
        assert spec.message_zone is None or spec.message_zone in zones
        assert spec.image_zone is None or spec.image_zone in zones
        assert {m.raw_material for m in spec.materials} <= raw
        assert any(p.customizable for p in category.products)


def test_colour_swatches_are_hex() -> None:
    colours = next(a for a in ATTRIBUTES if a.code == "color").values
    assert all(hex_ is not None and re.fullmatch(HEX_COLOR_PATTERN, hex_) for _, _, hex_ in colours)
