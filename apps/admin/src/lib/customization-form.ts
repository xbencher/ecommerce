import { z } from "zod";

/**
 * Customisation builder forms <-> the API's shapes. Zones are edited in percent of the mockup
 * (what admins think in) and stored as fractions; the API re-checks every rule.
 */

export const CODE = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/** Keeps a list's literal types (for `z.enum`) without a type assertion. */
function literals<const T extends readonly [string, ...string[]]>(values: T): T {
  return values;
}

/** The API's closed font list; the storefront self-hosts each of these. */
export const FONT_FAMILIES = literals([
  "Cormorant Garamond",
  "Bodoni Moda",
  "Pinyon Script",
  "Cinzel",
  "Playfair Display",
  "Great Vibes",
]);
export const CHARSETS = [
  { value: "monogram", label: "Monogram: letters and full stops (A.K.)" },
  { value: "latin_text", label: "Text: letters, digits, spaces and . , ' & - ! ?" },
] satisfies { value: string; label: string }[];
export const APPLIES_TO = [
  { value: "base", label: "Base colour" },
  { value: "trim", label: "Trim" },
  { value: "thread", label: "Thread" },
] satisfies { value: string; label: string }[];
export const KINDS = [
  { value: "color", label: "Colour" },
  { value: "material", label: "Material / texture" },
  { value: "image", label: "Customer image" },
  { value: "text", label: "Text / monogram" },
  { value: "font", label: "Lettering font" },
] satisfies { value: string; label: string }[];

const code = z.string().regex(CODE).max(64);
const fraction = z.number().min(0).max(1);
const size = z.number().gt(0).max(1);
const millimetres = z.int().min(5).max(2000).nullable();

export const zoneSchema = z
  .object({
    id: code,
    label: z.string().trim().min(1).max(60),
    side: z.enum(["front", "back"]),
    x: fraction,
    y: fraction,
    width: size,
    height: size,
    methods: z
      .array(z.enum(["print", "embroidery"]))
      .min(1)
      .max(2),
    width_mm: millimetres,
    height_mm: millimetres,
  })
  .refine((zone) => zone.x + zone.width <= 1 + 1e-9 && zone.y + zone.height <= 1 + 1e-9, {
    error: "zone must lie inside the mockup",
  })
  .refine((zone) => new Set(zone.methods).size === zone.methods.length);

export type ZoneInput = z.infer<typeof zoneSchema>;

export const zonesSchema = z
  .array(zoneSchema)
  .max(12)
  .refine((zones) => new Set(zones.map((zone) => zone.id)).size === zones.length, {
    error: "zone ids must be unique",
  });

/** A zone as typed in the editor: every number a string, in percent or millimetres. */
export interface ZoneDraft {
  readonly key: string;
  readonly id: string;
  readonly label: string;
  readonly side: "front" | "back";
  readonly x: string;
  readonly y: string;
  readonly width: string;
  readonly height: string;
  readonly print: boolean;
  readonly embroidery: boolean;
  readonly widthMm: string;
  readonly heightMm: string;
}

/** 0.25 -> "25", 0.333 -> "33.3": at most two decimals, no trailing zeros. */
export function toPercent(value: number): string {
  return String(Math.round(value * 10_000) / 100);
}

/** "25" -> 0.25; NaN when it is not a percentage. */
export function fromPercent(value: string): number {
  const trimmed = value.trim();
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(trimmed)) return Number.NaN;
  return Math.round(Number(trimmed) * 100) / 10_000;
}

function wholeOrNull(value: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  return /^\d{1,4}$/.test(trimmed) ? Number(trimmed) : Number.NaN;
}

export function toDraft(zone: ZoneInput, key: string): ZoneDraft {
  return {
    key,
    id: zone.id,
    label: zone.label,
    side: zone.side,
    x: toPercent(zone.x),
    y: toPercent(zone.y),
    width: toPercent(zone.width),
    height: toPercent(zone.height),
    print: zone.methods.includes("print"),
    embroidery: zone.methods.includes("embroidery"),
    widthMm: zone.width_mm === null ? "" : String(zone.width_mm),
    heightMm: zone.height_mm === null ? "" : String(zone.height_mm),
  };
}

/** The draft as the API expects it; numbers that do not parse become NaN and fail the schema. */
export function fromDraft(draft: ZoneDraft): Record<string, unknown> {
  const methods: string[] = [];
  if (draft.print) methods.push("print");
  if (draft.embroidery) methods.push("embroidery");
  return {
    id: draft.id.trim(),
    label: draft.label.trim(),
    side: draft.side,
    x: fromPercent(draft.x),
    y: fromPercent(draft.y),
    width: fromPercent(draft.width),
    height: fromPercent(draft.height),
    methods,
    width_mm: wholeOrNull(draft.widthMm),
    height_mm: wholeOrNull(draft.heightMm),
  };
}

/** Parses the editor's hidden `zones` field: JSON of `fromDraft` objects. */
export function parseZonesField(value: string): unknown {
  try {
    const parsed: unknown = JSON.parse(value);
    return parsed;
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------- option rules

const zoneIds = z.array(code).min(1).max(12);

export const rulesSchema = z.union([
  z.object({ color: z.object({ applies_to: z.enum(["base", "trim", "thread"]) }) }),
  z.object({ image: z.object({ zone_ids: zoneIds, max_images: z.int().min(1).max(4) }) }),
  z.object({
    text: z.object({
      zone_ids: zoneIds,
      max_length: z.int().min(1).max(60),
      charset: z.enum(["monogram", "latin_text"]),
      max_lines: z.int().min(1).max(3),
      uppercase: z.boolean(),
    }),
  }),
  z.object({}).strict(),
]);

interface RuleFields {
  readonly text: (name: string) => string;
  readonly all: (name: string) => string[];
  readonly checked: (name: string) => boolean;
}

function count(value: string): number {
  return /^\d{1,2}$/.test(value) ? Number(value) : Number.NaN;
}

/** The `rules` object for an option of `kind`, from its form fields. */
export function rulesFrom(kind: string, form: RuleFields): Record<string, unknown> {
  switch (kind) {
    case "color":
      return { color: { applies_to: form.text("applies_to") || "base" } };
    case "image":
      return {
        image: { zone_ids: form.all("zone_ids"), max_images: count(form.text("max_images")) },
      };
    case "text":
      return {
        text: {
          zone_ids: form.all("zone_ids"),
          max_length: count(form.text("max_length")),
          charset: form.text("charset"),
          max_lines: count(form.text("max_lines")),
          uppercase: form.checked("uppercase"),
        },
      };
    default:
      return {};
  }
}

/** Which kinds carry values chosen by the customer (the others are set by the customer). */
export function takesValues(kind: string): boolean {
  return kind === "color" || kind === "material" || kind === "font";
}
