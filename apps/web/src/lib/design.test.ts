import { describe, expect, it } from "vitest";

import {
  describeDesign,
  fitFontSize,
  initialState,
  parseStoredState,
  parseUploaded,
  placedRect,
  problemDetail,
  reconcile,
  specFrom,
  stateFromSpec,
  zoneRect,
  type Customizer,
  type DesignState,
} from "./design.ts";

const UPLOAD = "01a26601-0b44-732b-b706-a858b7004669";
const VARIANT = "01a26601-0c03-78b5-98e2-7985d662acb4";

function value(code: string, label: string, hex: string | null = null) {
  return {
    code,
    label,
    hex_color: hex,
    swatch_url: null,
    font_family: null,
    price_modifier_minor: 0,
    lead_time_modifier_days: 0,
  };
}

const CHEST: Customizer["zones"][number] = {
  id: "chest",
  label: "Chest",
  side: "front",
  x: 0.25,
  y: 0.2,
  width: 0.5,
  height: 0.4,
  methods: ["print", "embroidery"],
  width_mm: 200,
};

const customizer: Customizer = {
  product_id: "01a26601-0000-7000-8000-000000000001",
  name: "Pashmina shawl",
  path: "/shawls/pashmina",
  currency: "INR",
  price_minor: 1_000_000,
  lead_time_days: 7,
  variants: [
    {
      id: VARIANT,
      sku: "SHAWL-1",
      price_minor: 1_000_000,
      compare_at_price_minor: null,
      options: [],
    },
  ],
  front: { url: "https://media.test/front.png", width: 800, height: 1000 },
  back: null,
  zones: [CHEST],
  allow_custom_hex: true,
  min_upload_dpi: 150,
  max_upload_bytes: 10 * 1024 * 1024,
  options: [
    {
      code: "thread",
      kind: "color",
      label: "Thread colour",
      help_text: null,
      is_required: true,
      rules: { color: { applies_to: "thread" } },
      price_modifier_minor: 0,
      lead_time_modifier_days: 0,
      values: [value("gold", "Gold", "#C9A227"), value("ivory", "Ivory", "#F4EFE6")],
    },
    {
      code: "monogram",
      kind: "text",
      label: "Monogram",
      help_text: null,
      is_required: false,
      rules: {
        text: {
          zone_ids: ["chest"],
          max_length: 3,
          charset: "monogram",
          max_lines: 1,
          uppercase: true,
        },
      },
      price_modifier_minor: 150_000,
      lead_time_modifier_days: 2,
      values: [],
    },
    {
      code: "artwork",
      kind: "image",
      label: "Your artwork",
      help_text: null,
      is_required: false,
      rules: { image: { zone_ids: ["chest"], max_images: 1 } },
      price_modifier_minor: 0,
      lead_time_modifier_days: 0,
      values: [],
    },
  ],
};

function designed(): DesignState {
  return {
    ...initialState(customizer),
    texts: { monogram: { zone: "chest", text: "ak", colorHex: "#C9A227" } },
    images: {
      artwork: {
        zone: "chest",
        uploadId: UPLOAD,
        previewUrl: "https://uploads.test/preview.png?sig=1",
        width: 600,
        height: 600,
        placement: { x: 0.5, y: 0.5, scale: 1, rotation: 0 },
      },
    },
  };
}

describe("design state", () => {
  it("starts on the first base with required choices made", () => {
    const state = initialState(customizer);
    expect(state.variantId).toBe(VARIANT);
    expect(state.choices).toEqual({ thread: "gold" });
  });

  it("builds the API spec in option order", () => {
    expect(specFrom(customizer, designed())).toEqual({
      version: 1,
      selections: [
        { kind: "color", option: "thread", value: "gold" },
        { kind: "text", option: "monogram", zone: "chest", text: "ak", color_hex: "#C9A227" },
        {
          kind: "image",
          option: "artwork",
          zone: "chest",
          upload_id: UPLOAD,
          placement: { x: 0.5, y: 0.5, scale: 1, rotation: 0 },
        },
      ],
    });
  });

  it("leaves out empty text and prefers a custom colour", () => {
    const state = {
      ...designed(),
      customHex: { thread: "#123456" },
      texts: { monogram: { zone: "chest", text: "  ", colorHex: null } },
    };
    expect(specFrom(customizer, state).selections.slice(0, 2)).toEqual([
      { kind: "color", option: "thread", custom_hex: "#123456" },
      {
        kind: "image",
        option: "artwork",
        zone: "chest",
        upload_id: UPLOAD,
        placement: { x: 0.5, y: 0.5, scale: 1, rotation: 0 },
      },
    ]);
  });

  it("round-trips through a saved design", () => {
    const state = designed();
    const back = stateFromSpec(specFrom(customizer, state), {
      variantId: VARIANT,
      name: null,
      images: [
        {
          upload_id: UPLOAD,
          preview_url: "https://uploads.test/preview.png?sig=1",
          width: 600,
          height: 600,
        },
      ],
    });
    expect(back).toEqual(state);
  });

  it("survives sessionStorage and drops what no longer exists", () => {
    const stored = parseStoredState(JSON.stringify({ ...designed(), choices: { thread: "red" } }));
    expect(stored).not.toBeNull();
    if (stored === null) return;
    expect(reconcile(customizer, stored).choices).toEqual({});
    expect(parseStoredState("{oops")).toBeNull();
    expect(parseStoredState(JSON.stringify({ variantId: 5 }))).toBeNull();
  });

  it("refuses non-http preview URLs from storage", () => {
    const state = designed();
    const tampered = {
      ...state,
      images: {
        artwork: { ...state.images["artwork"], previewUrl: "javascript:alert(1)" },
      },
    };
    expect(parseStoredState(JSON.stringify(tampered))).toBeNull();
  });

  it("describes the preview in words", () => {
    expect(describeDesign(customizer, designed(), "front")).toBe(
      "Front of Pashmina shawl. Thread colour: Gold; Monogram “ak”; Your artwork: your image.",
    );
  });
});

describe("canvas geometry", () => {
  const zone = zoneRect(CHEST, 800, 1000);

  it("maps a zone to pixels", () => {
    expect(zone).toEqual({ x: 200, y: 200, width: 400, height: 400 });
  });

  it("fits an image inside its zone and centres it on the placement", () => {
    expect(placedRect(zone, 1200, 600, { x: 0.5, y: 0.5, scale: 1, rotation: 0 })).toEqual({
      x: 200,
      y: 300,
      width: 400,
      height: 200,
    });
    const half = placedRect(zone, 600, 600, { x: 0, y: 0, scale: 0.5, rotation: 0 });
    expect(half).toEqual({ x: 100, y: 100, width: 200, height: 200 });
  });

  it("shrinks text until every line fits", () => {
    const measure = (line: string, size: number): number => line.length * size * 0.6;
    const size = fitFontSize(["ABCDEFGHIJ"], zone, measure);
    expect(size * 10 * 0.6).toBeLessThanOrEqual(zone.width * 0.9);
    expect(fitFontSize(["A"], zone, measure)).toBe(320);
  });
});

describe("reading what the browser cannot trust", () => {
  it("keeps only known fields and refuses prototype keys", () => {
    const state = { ...designed(), extra: "ignored" };
    const stored = parseStoredState(JSON.stringify(state));
    expect(stored).toEqual(designed());
    expect(parseStoredState('{"choices":{"__proto__":"x"}}')).toBeNull();
    const nan = {
      ...designed(),
      images: { artwork: { ...designed().images["artwork"], width: 0 } },
    };
    expect(parseStoredState(JSON.stringify(nan))).toBeNull();
  });

  it("reads an upload answer and a problem's message", () => {
    const answer = { id: UPLOAD, preview_url: "https://cdn.test/a.webp", width: 800, height: 600 };
    expect(parseUploaded(answer)).toEqual({
      id: UPLOAD,
      previewUrl: "https://cdn.test/a.webp",
      width: 800,
      height: 600,
    });
    expect(parseUploaded({ ...answer, preview_url: "data:image/png;base64,AA" })).toBeNull();
    expect(parseUploaded({ detail: "Too large" })).toBeNull();
    expect(problemDetail({ detail: "Too large" })).toBe("Too large");
    expect(problemDetail({ detail: "x".repeat(501) })).toBeNull();
    expect(problemDetail("nope")).toBeNull();
  });
});
