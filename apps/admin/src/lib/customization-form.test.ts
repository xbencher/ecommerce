import { describe, expect, it } from "vitest";

import {
  fromDraft,
  fromPercent,
  parseZonesField,
  rulesFrom,
  rulesSchema,
  takesValues,
  toDraft,
  toPercent,
  zonesSchema,
  type ZoneInput,
} from "./customization-form.ts";

const chest: ZoneInput = {
  id: "chest",
  label: "Chest",
  side: "front",
  x: 0.25,
  y: 0.2,
  width: 0.5,
  height: 0.4,
  methods: ["print", "embroidery"],
  width_mm: 200,
  height_mm: null,
};

function fields(values: Record<string, string | string[]>): Parameters<typeof rulesFrom>[1] {
  return {
    text: (name) => {
      const value = values[name];
      return typeof value === "string" ? value : "";
    },
    all: (name) => {
      const value = values[name];
      return Array.isArray(value) ? value : [];
    },
    checked: (name) => values[name] === "on",
  };
}

describe("percent fields", () => {
  it("round-trips fractions through percent text", () => {
    expect(toPercent(0.25)).toBe("25");
    expect(toPercent(1 / 3)).toBe("33.33");
    expect(fromPercent("33.33")).toBe(0.3333);
    expect(fromPercent(" 5 ")).toBe(0.05);
  });

  it("refuses text that is not a percentage", () => {
    for (const bad of ["", "abc", "-5", "1e2", "12.345"]) {
      expect(fromPercent(bad)).toBeNaN();
    }
  });
});

describe("zone drafts", () => {
  it("round-trips a zone", () => {
    expect(zonesSchema.parse([fromDraft(toDraft(chest, "k"))])).toEqual([chest]);
  });

  it("refuses zones outside the mockup, duplicate ids and no method", () => {
    const outside = { ...toDraft(chest, "a"), x: "60" };
    expect(zonesSchema.safeParse([fromDraft(outside)]).success).toBe(false);
    const twice = [fromDraft(toDraft(chest, "a")), fromDraft(toDraft(chest, "b"))];
    expect(zonesSchema.safeParse(twice).success).toBe(false);
    const none = { ...toDraft(chest, "a"), print: false, embroidery: false };
    expect(zonesSchema.safeParse([fromDraft(none)]).success).toBe(false);
    const tiny = { ...toDraft(chest, "a"), widthMm: "2" };
    expect(zonesSchema.safeParse([fromDraft(tiny)]).success).toBe(false);
  });

  it("reads the hidden field defensively", () => {
    expect(parseZonesField("[]")).toEqual([]);
    expect(parseZonesField("{not json")).toBeNull();
  });
});

describe("option rules", () => {
  it("builds the rules for each kind", () => {
    const image = rulesFrom("image", fields({ zone_ids: ["chest"], max_images: "2" }));
    expect(rulesSchema.parse(image)).toEqual({ image: { zone_ids: ["chest"], max_images: 2 } });
    const text = rulesFrom(
      "text",
      fields({
        zone_ids: ["chest"],
        max_length: "3",
        charset: "monogram",
        max_lines: "1",
        uppercase: "on",
      }),
    );
    expect(rulesSchema.parse(text)).toEqual({
      text: {
        zone_ids: ["chest"],
        max_length: 3,
        charset: "monogram",
        max_lines: 1,
        uppercase: true,
      },
    });
    expect(rulesFrom("color", fields({}))).toEqual({ color: { applies_to: "base" } });
    expect(rulesFrom("material", fields({}))).toEqual({});
  });

  it("refuses an image option without a zone", () => {
    const rules = rulesFrom("image", fields({ max_images: "1" }));
    expect(rulesSchema.safeParse(rules).success).toBe(false);
  });

  it("knows which kinds have values", () => {
    expect(["color", "material", "font"].every(takesValues)).toBe(true);
    expect(["image", "text"].some(takesValues)).toBe(false);
  });
});
