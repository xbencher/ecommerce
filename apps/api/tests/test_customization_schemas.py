import uuid

import pytest
from pydantic import ValidationError

from commerce_api.db.enums import CustomizationKind
from commerce_api.domain.customization import (
    DesignSpec,
    ImageConfig,
    TextCharset,
    TextConfig,
    parse_option_config,
    parse_zones,
    validate_custom_text,
)

ZONE = {
    "id": "corner",
    "label": "Corner",
    "side": "front",
    "x": 0.7,
    "y": 0.7,
    "width": 0.2,
    "height": 0.2,
    "methods": ["embroidery"],
}


class TestZones:
    def test_valid_zones_parse_from_json_lists(self) -> None:
        zones = parse_zones([ZONE, {**ZONE, "id": "centre", "x": 0.1, "y": 0.1}])
        assert [z.id for z in zones] == ["corner", "centre"]

    @pytest.mark.parametrize(
        "patch",
        [
            {"x": 0.9},  # overflows the mockup
            {"width": 0},
            {"methods": []},
            {"methods": ["print", "print"]},
            {"methods": ["laser"]},
            {"side": "inside"},
            {"id": "Not A Slug"},
            {"x": "0.5"},  # strict: no string coercion
            {"extra": 1},
        ],
    )
    def test_invalid_zone(self, patch: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            parse_zones([{**ZONE, **patch}])

    def test_duplicate_zone_ids(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            parse_zones([ZONE, ZONE])


class TestOptionConfig:
    def test_parses_by_kind(self) -> None:
        config = parse_option_config(
            CustomizationKind.TEXT,
            {"zone_ids": ["corner"], "max_length": 3, "charset": "monogram", "uppercase": True},
        )
        assert isinstance(config, TextConfig)
        assert isinstance(
            parse_option_config(CustomizationKind.IMAGE, {"zone_ids": ["centre"]}), ImageConfig
        )

    def test_rejects_unknown_fields_and_kind_mismatch(self) -> None:
        with pytest.raises(ValidationError):
            parse_option_config(CustomizationKind.MATERIAL, {"zone_ids": ["x"]})
        with pytest.raises(ValidationError):
            parse_option_config(CustomizationKind.TEXT, {"zone_ids": ["corner"]})


class TestCustomText:
    monogram = TextConfig(
        zone_ids=["corner"], max_length=3, charset=TextCharset.MONOGRAM, uppercase=True
    )
    message = TextConfig(
        zone_ids=["centre"], max_length=12, charset=TextCharset.LATIN_TEXT, max_lines=2
    )

    def test_monogram_is_normalised_and_uppercased(self) -> None:
        assert validate_custom_text("  a.k ", self.monogram) == "A.K"

    @pytest.mark.parametrize("text", ["", "ABCD", "A K", "A1", "<b>", "Å.K"])
    def test_monogram_rejections(self, text: str) -> None:
        with pytest.raises(ValueError, match=r".+"):
            validate_custom_text(text, self.monogram)

    def test_message_lines_and_length(self) -> None:
        assert validate_custom_text("Love,\nMaya!", self.message) == "Love,\nMaya!"
        with pytest.raises(ValueError, match="line"):
            validate_custom_text("a\nb\nc", self.message)
        with pytest.raises(ValueError, match="characters"):
            validate_custom_text("x" * 13, self.message)
        with pytest.raises(ValueError, match="allowed"):
            validate_custom_text("<script>", self.message)


class TestDesignSpec:
    def test_valid_spec_round_trips_through_json(self) -> None:
        spec = DesignSpec.model_validate(
            {
                "version": 1,
                "selections": [
                    {"kind": "color", "option": "colour", "value": "noir"},
                    {"kind": "material", "option": "material", "value": "silk-twill"},
                    {"kind": "text", "option": "monogram", "zone": "corner", "text": "AK"},
                    {
                        "kind": "image",
                        "option": "artwork",
                        "zone": "centre",
                        "upload_id": str(uuid.uuid4()),
                    },
                ],
            },
            strict=False,
        )
        assert DesignSpec.model_validate_json(spec.model_dump_json()) == spec

    def test_color_needs_exactly_one_choice(self) -> None:
        for selection in (
            {"kind": "color", "option": "colour"},
            {"kind": "color", "option": "colour", "value": "noir", "custom_hex": "#000000"},
        ):
            with pytest.raises(ValidationError):
                DesignSpec.model_validate({"selections": [selection]})

    def test_single_choice_options_cannot_repeat(self) -> None:
        with pytest.raises(ValidationError, match="once"):
            DesignSpec.model_validate(
                {
                    "selections": [
                        {"kind": "color", "option": "colour", "value": "noir"},
                        {"kind": "color", "option": "colour", "value": "ivory"},
                    ]
                }
            )

    def test_unknown_kind_and_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            DesignSpec.model_validate({"selections": [{"kind": "glitter", "option": "x"}]})
        with pytest.raises(ValidationError):
            DesignSpec.model_validate({"selections": [], "price": 1})
