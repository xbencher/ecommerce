"""Demo catalog for development and staging: four categories, six products each.

Prices are whole rupees here and converted to paise on insert. GST rates are illustrative only:
confirm HSN codes and rates with a tax adviser; rates become admin-editable in CP-9.
"""

from dataclasses import dataclass, field

from commerce_api.db.enums import AttributeKind, MaterialUnit


@dataclass(frozen=True, slots=True)
class AttributeSeed:
    code: str
    name: str
    kind: AttributeKind
    is_variant_axis: bool
    is_filterable: bool
    # (code, label, hex colour or None)
    values: tuple[tuple[str, str, str | None], ...]


@dataclass(frozen=True, slots=True)
class ProductSeed:
    slug: str
    code: str
    name: str
    subtitle: str
    description: str
    price_inr: int
    material: str
    colors: tuple[str, ...]
    sizes: tuple[str, ...]
    customizable: bool
    ready_stock: bool = True
    compare_at_inr: int | None = None
    hardware: str | None = None
    lead_time_days: int = 0


@dataclass(frozen=True, slots=True)
class CategorySeed:
    slug: str
    name: str
    description: str
    sku_prefix: str
    size_attribute: str
    # Extra price per size code, in rupees.
    size_surcharge_inr: dict[str, int]
    care_instructions: str
    size_guide: str
    hsn_code: str
    gst_rate_bps: int
    extra_attributes: tuple[str, ...]
    products: tuple[ProductSeed, ...]
    customization: "CustomizationSeed"


@dataclass(frozen=True, slots=True)
class ZoneSeed:
    id: str
    label: str
    side: str
    x: float
    y: float
    width: float
    height: float
    methods: tuple[str, ...]
    # Printed width on the finished piece, for the artwork resolution (DPI) check.
    width_mm: int | None = None


@dataclass(frozen=True, slots=True)
class MaterialChoice:
    code: str
    label: str
    raw_material: str
    quantity: int
    price_inr: int = 0
    lead_days: int = 0


@dataclass(frozen=True, slots=True)
class CustomizationSeed:
    zones: tuple[ZoneSeed, ...]
    allow_custom_hex: bool
    base_lead_days: int
    materials: tuple[MaterialChoice, ...]
    monogram_zone: str
    monogram_price_inr: int
    message_zone: str | None = None
    image_zone: str | None = None
    image_price_inr: int = 0


@dataclass(frozen=True, slots=True)
class RawMaterialSeed:
    code: str
    name: str
    unit: MaterialUnit
    on_hand: int
    low_stock_threshold: int


ATTRIBUTES: tuple[AttributeSeed, ...] = (
    AttributeSeed(
        "color",
        "Colour",
        AttributeKind.COLOR,
        is_variant_axis=True,
        is_filterable=True,
        values=(
            ("noir", "Noir", "#0B0B0C"),
            ("ivory", "Ivory", "#F7F3EC"),
            ("bordeaux", "Bordeaux", "#5A1E2B"),
            ("champagne", "Champagne", "#C6A15B"),
            ("camel", "Camel", "#B08D57"),
            ("forest", "Forest", "#2F4A3A"),
            ("navy", "Navy", "#1F2A44"),
            ("blush", "Blush", "#D8B4A6"),
            ("fuchsia", "Fuchsia", "#E0218A"),
        ),
    ),
    AttributeSeed(
        "bandana_size",
        "Size",
        AttributeKind.SELECT,
        is_variant_axis=True,
        is_filterable=True,
        values=(
            ("55x55", "55 × 55 cm", None),
            ("70x70", "70 × 70 cm", None),
            ("90x90", "90 × 90 cm", None),
        ),
    ),
    AttributeSeed(
        "muffler_size",
        "Size",
        AttributeKind.SELECT,
        is_variant_axis=True,
        is_filterable=True,
        values=(("standard", "180 × 30 cm", None), ("wide", "200 × 70 cm", None)),
    ),
    AttributeSeed(
        "bag_size",
        "Size",
        AttributeKind.SELECT,
        is_variant_axis=True,
        is_filterable=True,
        values=(("mini", "Mini", None), ("small", "Small", None), ("medium", "Medium", None)),
    ),
    AttributeSeed(
        "tshirt_size",
        "Size",
        AttributeKind.SELECT,
        is_variant_axis=True,
        is_filterable=True,
        values=(("s", "S", None), ("m", "M", None), ("l", "L", None), ("xl", "XL", None)),
    ),
    AttributeSeed(
        "material",
        "Material",
        AttributeKind.SELECT,
        is_variant_axis=False,
        is_filterable=True,
        values=(
            ("silk-twill", "Silk twill", None),
            ("cotton-voile", "Cotton voile", None),
            ("cashmere", "Cashmere", None),
            ("merino-wool", "Merino wool", None),
            ("calf-leather", "Calf leather", None),
            ("suede", "Suede", None),
            ("cotton-jersey", "Cotton jersey", None),
        ),
    ),
    AttributeSeed(
        "hardware",
        "Hardware",
        AttributeKind.SELECT,
        is_variant_axis=False,
        is_filterable=True,
        values=(("gold-tone", "Gold-tone", None), ("silver-tone", "Silver-tone", None)),
    ),
)

RAW_MATERIALS: tuple[RawMaterialSeed, ...] = (
    RawMaterialSeed("silk-twill", "Silk twill, 90 cm roll", MaterialUnit.METER, 240, 40),
    RawMaterialSeed("heavy-silk-twill", "Heavy silk twill, 90 cm roll", MaterialUnit.METER, 80, 20),
    RawMaterialSeed("cotton-voile", "Cotton voile, 110 cm roll", MaterialUnit.METER, 150, 30),
    RawMaterialSeed("cashmere-yarn", "Cashmere yarn", MaterialUnit.GRAM, 25_000, 5_000),
    RawMaterialSeed("baby-cashmere-yarn", "Baby cashmere yarn", MaterialUnit.GRAM, 8_000, 2_000),
    RawMaterialSeed("calf-leather", "Calf leather hide", MaterialUnit.SQUARE_METER, 60, 10),
    RawMaterialSeed("grained-calf", "Grained calf leather hide", MaterialUnit.SQUARE_METER, 20, 5),
    RawMaterialSeed("suede", "Suede hide", MaterialUnit.SQUARE_METER, 30, 8),
    RawMaterialSeed(
        "cotton-jersey", "Organic cotton jersey, 180 cm roll", MaterialUnit.METER, 300, 50
    ),
    RawMaterialSeed(
        "heavy-jersey", "Heavyweight cotton jersey, 180 cm roll", MaterialUnit.METER, 120, 25
    ),
)

FONTS: tuple[tuple[str, str, str], ...] = (
    ("classic-serif", "Classic serif", "Cormorant Garamond"),
    ("roman", "Roman", "Bodoni Moda"),
    ("script", "Script", "Pinyon Script"),
)

_SILK_CARE = (
    "Dry clean only. Store folded in the dust bag provided, away from direct sunlight. "
    "Steam gently on the reverse; never iron the rolled edges."
)
_CASHMERE_CARE = (
    "Hand wash cold with a wool detergent, or dry clean. Dry flat in shape. "
    "Rest for a day between wears; use a cashmere comb to lift any pilling."
)
_JERSEY_CARE = (
    "Machine wash cold, inside out, with similar colours. Do not tumble dry; dry flat in the "
    "shade. Iron on the reverse, never over the print or embroidery."
)
_LEATHER_CARE = (
    "Wipe with a soft dry cloth. Keep away from water, oils and perfume. Store stuffed, in "
    "its dust bag. Our atelier offers complimentary conditioning in the first year."
)

CATEGORIES: tuple[CategorySeed, ...] = (
    CategorySeed(
        slug="bandanas",
        name="Bandanas",
        description="Hand-rolled silk and cotton squares, printed and finished in our atelier.",
        sku_prefix="BAN",
        size_attribute="bandana_size",
        size_surcharge_inr={"55x55": 0, "70x70": 900, "90x90": 1_800},
        care_instructions=_SILK_CARE,
        size_guide="55 cm: neck or wrist. 70 cm: neck, hair or bag. 90 cm: head, shoulders.",
        hsn_code="6214",
        gst_rate_bps=1_200,
        extra_attributes=("material",),
        products=(
            ProductSeed(
                "silk-paisley-noir",
                "SPN",
                "Silk Paisley Noir",
                "Hand-rolled silk twill",
                "A paisley drawn in our studio and printed on silk twill, edges rolled by hand.",
                6_500,
                "silk-twill",
                ("noir", "bordeaux"),
                ("55x55", "70x70"),
                customizable=True,
                lead_time_days=7,
            ),
            ProductSeed(
                "atelier-monogram-bandana",
                "AMB",
                "Atelier Monogram Bandana",
                "Silk twill, made for your initials",
                "A quiet border of champagne piping framing a corner reserved for your monogram.",
                7_800,
                "silk-twill",
                ("ivory", "champagne", "noir"),
                ("55x55", "70x70", "90x90"),
                customizable=True,
                lead_time_days=7,
            ),
            ProductSeed(
                "equestrian-heritage",
                "EQH",
                "Equestrian Heritage",
                "Archive print, silk twill",
                "Bridles and stirrups from our archive, reissued in deep navy and bordeaux.",
                8_900,
                "silk-twill",
                ("navy", "bordeaux"),
                ("70x70", "90x90"),
                customizable=False,
                compare_at_inr=10_500,
            ),
            ProductSeed(
                "indigo-cotton-voile",
                "ICV",
                "Indigo Cotton Voile",
                "Featherlight cotton",
                "Airy cotton voile for warm days, softly faded with a hand-stitched hem.",
                3_200,
                "cotton-voile",
                ("navy", "ivory"),
                ("55x55",),
                customizable=True,
                lead_time_days=5,
            ),
            ProductSeed(
                "botanical-garden",
                "BTG",
                "Botanical Garden",
                "Silk twill, watercolour print",
                "Ferns and wild roses painted in watercolour, printed in twelve colours.",
                8_200,
                "silk-twill",
                ("forest", "blush"),
                ("70x70", "90x90"),
                customizable=True,
                lead_time_days=7,
            ),
            ProductSeed(
                "noir-rolled-edge",
                "NRE",
                "Noir Rolled Edge",
                "Plain silk twill",
                "Pure black silk, nothing else: the edge is rolled and stitched by hand.",
                5_900,
                "silk-twill",
                ("noir",),
                ("55x55", "70x70"),
                customizable=False,
            ),
        ),
        customization=CustomizationSeed(
            zones=(
                ZoneSeed("centre", "Centre", "front", 0.2, 0.2, 0.6, 0.6, ("print",), 330),
                ZoneSeed("corner", "Corner", "front", 0.72, 0.72, 0.2, 0.2, ("embroidery",), 110),
            ),
            allow_custom_hex=True,
            base_lead_days=7,
            materials=(
                MaterialChoice("silk-twill", "Silk twill", "silk-twill", 1),
                MaterialChoice(
                    "heavy-silk-twill", "Heavy silk twill", "heavy-silk-twill", 1, 1_800, 2
                ),
            ),
            monogram_zone="corner",
            monogram_price_inr=1_500,
            message_zone="centre",
            image_zone="centre",
            image_price_inr=2_500,
        ),
    ),
    CategorySeed(
        slug="mufflers",
        name="Mufflers",
        description="Cashmere and merino mufflers, woven and finished by hand.",
        sku_prefix="MUF",
        size_attribute="muffler_size",
        size_surcharge_inr={"standard": 0, "wide": 3_000},
        care_instructions=_CASHMERE_CARE,
        size_guide="Standard 180 × 30 cm wraps twice. Wide 200 × 70 cm doubles as a stole.",
        hsn_code="6214",
        gst_rate_bps=1_200,
        extra_attributes=("material",),
        products=(
            ProductSeed(
                "classic-cashmere-muffler",
                "CCM",
                "Classic Cashmere Muffler",
                "Two-ply Mongolian cashmere",
                "Our signature muffler, woven from two-ply cashmere and brushed for softness.",
                18_500,
                "cashmere",
                ("camel", "noir", "ivory"),
                ("standard", "wide"),
                customizable=True,
                lead_time_days=10,
            ),
            ProductSeed(
                "herringbone-merino",
                "HBM",
                "Herringbone Merino",
                "Extra-fine merino wool",
                "A herringbone weave in extra-fine merino, warm without weight.",
                9_800,
                "merino-wool",
                ("forest", "navy"),
                ("standard",),
                customizable=True,
                lead_time_days=8,
            ),
            ProductSeed(
                "ribbed-cashmere-noir",
                "RCN",
                "Ribbed Cashmere Noir",
                "Knitted cashmere",
                "A deep rib knitted in black cashmere, finished with a tubular edge.",
                16_900,
                "cashmere",
                ("noir",),
                ("standard",),
                customizable=False,
            ),
            ProductSeed(
                "fringed-cashmere",
                "FRC",
                "Fringed Cashmere",
                "Cashmere with hand-knotted fringe",
                "Generous cashmere with a fringe knotted by hand, strand by strand.",
                21_500,
                "cashmere",
                ("bordeaux", "champagne"),
                ("wide",),
                customizable=True,
                lead_time_days=12,
            ),
            ProductSeed(
                "double-face-cashmere",
                "DFC",
                "Double-Face Cashmere",
                "Reversible two-colour cashmere",
                "Two colours woven as one cloth: navy on one face, camel on the other.",
                24_000,
                "cashmere",
                ("navy", "camel"),
                ("standard",),
                customizable=False,
                compare_at_inr=27_500,
            ),
            ProductSeed(
                "monogram-merino-muffler",
                "MMM",
                "Monogram Merino Muffler",
                "Merino, embroidered to order",
                "Soft merino with a corner reserved for your initials, embroidered in silk thread.",
                11_200,
                "merino-wool",
                ("ivory", "bordeaux"),
                ("standard",),
                customizable=True,
                lead_time_days=8,
            ),
        ),
        customization=CustomizationSeed(
            zones=(
                ZoneSeed(
                    "end-left", "Left end", "front", 0.05, 0.75, 0.25, 0.2, ("embroidery",), 80
                ),
                ZoneSeed(
                    "end-right",
                    "Right end",
                    "front",
                    0.7,
                    0.75,
                    0.25,
                    0.2,
                    ("print", "embroidery"),
                    80,
                ),
            ),
            allow_custom_hex=False,
            base_lead_days=10,
            materials=(
                MaterialChoice("cashmere", "Cashmere", "cashmere-yarn", 180),
                MaterialChoice(
                    "baby-cashmere", "Baby cashmere", "baby-cashmere-yarn", 160, 6_000, 5
                ),
            ),
            monogram_zone="end-right",
            monogram_price_inr=1_500,
            image_zone="end-left",
            image_price_inr=2_500,
        ),
    ),
    CategorySeed(
        slug="handbags",
        name="Handbags",
        description="Leather and suede handbags, cut and stitched in our atelier.",
        sku_prefix="BAG",
        size_attribute="bag_size",
        size_surcharge_inr={"mini": 0, "small": 0, "medium": 8_000},
        care_instructions=_LEATHER_CARE,
        size_guide="Mini: phone and cards. Small: everyday essentials. Medium: fits a tablet.",
        hsn_code="4202",
        gst_rate_bps=1_800,
        extra_attributes=("material", "hardware"),
        products=(
            ProductSeed(
                "atelier-top-handle",
                "ATH",
                "Atelier Top Handle",
                "Calf leather, gold-tone hardware",
                "A structured top handle in smooth calf, with a flap ready for your initials.",
                68_000,
                "calf-leather",
                ("noir", "bordeaux"),
                ("small", "medium"),
                customizable=True,
                hardware="gold-tone",
                lead_time_days=21,
            ),
            ProductSeed(
                "suede-hobo",
                "SHB",
                "Suede Hobo",
                "Soft suede, slouched shape",
                "An unlined suede hobo that softens and shapes itself to you over time.",
                54_000,
                "suede",
                ("camel", "forest"),
                ("medium",),
                customizable=False,
                hardware="silver-tone",
            ),
            ProductSeed(
                "mini-crossbody",
                "MCB",
                "Mini Crossbody",
                "Calf leather, adjustable strap",
                "Small enough for an evening, with an adjustable strap and a magnetic flap.",
                38_500,
                "calf-leather",
                ("noir", "ivory", "blush"),
                ("mini",),
                customizable=True,
                hardware="gold-tone",
                lead_time_days=18,
            ),
            ProductSeed(
                "structured-tote",
                "STT",
                "Structured Tote",
                "Calf leather, open top",
                "A tote that holds its shape, with a zipped inner pocket and leather base.",
                82_000,
                "calf-leather",
                ("noir", "camel"),
                ("medium",),
                customizable=True,
                hardware="gold-tone",
                lead_time_days=25,
            ),
            ProductSeed(
                "evening-clutch",
                "EVC",
                "Evening Clutch",
                "Calf leather, champagne lining",
                "A slim clutch with a hidden wrist strap and a champagne silk lining.",
                29_500,
                "calf-leather",
                ("champagne", "noir"),
                ("mini",),
                customizable=False,
                compare_at_inr=34_000,
                hardware="gold-tone",
            ),
            ProductSeed(
                "saddle-bag",
                "SDB",
                "Saddle Bag",
                "Calf leather, hand-stitched",
                "A saddle silhouette saddle-stitched by hand with waxed linen thread.",
                46_000,
                "calf-leather",
                ("bordeaux", "camel"),
                ("small",),
                customizable=True,
                hardware="silver-tone",
                lead_time_days=20,
            ),
        ),
        customization=CustomizationSeed(
            zones=(
                ZoneSeed(
                    "flap", "Flap", "front", 0.3, 0.25, 0.4, 0.15, ("print", "embroidery"), 120
                ),
                ZoneSeed(
                    "interior-tag", "Interior tag", "back", 0.4, 0.4, 0.2, 0.1, ("print",), 40
                ),
            ),
            allow_custom_hex=False,
            base_lead_days=18,
            materials=(
                MaterialChoice("smooth-calf", "Smooth calf", "calf-leather", 1),
                MaterialChoice("grained-calf", "Grained calf", "grained-calf", 1, 12_000, 10),
            ),
            monogram_zone="flap",
            monogram_price_inr=2_500,
        ),
    ),
    CategorySeed(
        slug="t-shirts",
        name="T-shirts",
        description="Organic cotton tees, cut, sewn and printed in small runs in our atelier.",
        sku_prefix="TEE",
        size_attribute="tshirt_size",
        size_surcharge_inr={"s": 0, "m": 0, "l": 0, "xl": 200},
        care_instructions=_JERSEY_CARE,
        size_guide="Relaxed fit. S: chest 102 cm. M: 108 cm. L: 114 cm. XL: 120 cm.",
        hsn_code="6109",
        gst_rate_bps=500,
        extra_attributes=("material",),
        products=(
            ProductSeed(
                "essential-crew-tee",
                "ECT",
                "Essential Crew Tee",
                "Organic cotton jersey",
                "The everyday crew neck in soft 180 gsm organic cotton, garment washed for drape.",
                1_800,
                "cotton-jersey",
                ("noir", "ivory", "fuchsia"),
                ("s", "m", "l", "xl"),
                customizable=True,
                lead_time_days=4,
            ),
            ProductSeed(
                "heavyweight-boxy-tee",
                "HBT",
                "Heavyweight Boxy Tee",
                "240 gsm, dropped shoulder",
                "A boxy cut in dense heavyweight jersey that holds its shape wash after wash.",
                2_600,
                "cotton-jersey",
                ("noir", "camel", "forest"),
                ("m", "l", "xl"),
                customizable=True,
                lead_time_days=5,
            ),
            ProductSeed(
                "monogram-pocket-tee",
                "MPT",
                "Monogram Pocket Tee",
                "Chest pocket, made for your initials",
                "A patch pocket on the chest with room above it for an embroidered monogram.",
                2_200,
                "cotton-jersey",
                ("ivory", "navy"),
                ("s", "m", "l"),
                customizable=True,
                lead_time_days=6,
            ),
            ProductSeed(
                "pink-signature-tee",
                "PST",
                "Pink Signature Tee",
                "Organic cotton, tonal print",
                "Our signature fuchsia tee with a tonal GenzCorners print across the chest.",
                2_400,
                "cotton-jersey",
                ("fuchsia", "noir"),
                ("s", "m", "l", "xl"),
                customizable=False,
                compare_at_inr=2_900,
            ),
            ProductSeed(
                "striped-breton-tee",
                "SBT",
                "Striped Breton Tee",
                "Yarn-dyed stripe",
                "A yarn-dyed stripe in a slim cut, with a slightly longer body and back hem.",
                2_100,
                "cotton-jersey",
                ("navy", "bordeaux"),
                ("s", "m", "l"),
                customizable=False,
            ),
            ProductSeed(
                "oversized-graphic-tee",
                "OGT",
                "Oversized Graphic Tee",
                "Screen-printed back graphic",
                "An oversized tee with a hand-pulled screen print across the back.",
                2_800,
                "cotton-jersey",
                ("noir", "blush"),
                ("m", "l", "xl"),
                customizable=True,
                lead_time_days=6,
            ),
        ),
        customization=CustomizationSeed(
            zones=(
                ZoneSeed("chest", "Chest", "front", 0.3, 0.25, 0.4, 0.3, ("print",), 280),
                ZoneSeed(
                    "left-chest", "Left chest", "front", 0.58, 0.22, 0.14, 0.1, ("embroidery",), 90
                ),
                ZoneSeed("back", "Back", "back", 0.25, 0.2, 0.5, 0.45, ("print",), 340),
            ),
            allow_custom_hex=True,
            base_lead_days=4,
            materials=(
                MaterialChoice("cotton-jersey", "Organic cotton jersey", "cotton-jersey", 1),
                MaterialChoice("heavy-jersey", "Heavyweight jersey", "heavy-jersey", 1, 600, 1),
            ),
            monogram_zone="left-chest",
            monogram_price_inr=500,
            message_zone="back",
            image_zone="chest",
            image_price_inr=800,
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class SeedSummary:
    categories: int = 0
    attributes: int = 0
    products: int = 0
    variants: int = 0
    templates: int = 0
    raw_materials: int = 0
    skipped: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)
