import type { components } from "@repo/api-client";

/**
 * The customizer's state, the API's design spec built from it, and the geometry the preview
 * canvas draws with. No DOM and no server code: shared by the customizer, the shared-design
 * page and their tests. The API re-validates and prices every spec; nothing here is trusted.
 */

export type Customizer = components["schemas"]["CustomizerOut"];
export type PublicOption = components["schemas"]["PublicOption"];
export type Zone = components["schemas"]["Zone"];
export type DesignSpec = components["schemas"]["DesignSpec"];
export type Quote = components["schemas"]["QuoteOut"];
type Selection = DesignSpec["selections"][number];

export interface Placement {
  /** Centre of the image within its zone, 0–1 across and down. */
  x: number;
  y: number;
  /** 1 fits the image inside the zone. */
  scale: number;
  /** Degrees, -180 to 180. */
  rotation: number;
}

export interface PlacedImage {
  zone: string;
  uploadId: string;
  previewUrl: string;
  width: number;
  height: number;
  placement: Placement;
}

export interface TextEntry {
  zone: string;
  text: string;
  colorHex: string | null;
}

/** What the shopper has chosen; also what survives a sign-in round trip (sessionStorage). */
export interface DesignState {
  variantId: string | null;
  /** Colour, material and font options: option code -> value code. */
  choices: Record<string, string>;
  /** Colour options answered with a custom colour instead of a swatch. */
  customHex: Record<string, string>;
  texts: Record<string, TextEntry>;
  images: Record<string, PlacedImage>;
  name: string;
}

/** An upload the API accepted, as the browser needs it. */
export interface Uploaded {
  readonly id: string;
  readonly previewUrl: string;
  readonly width: number;
  readonly height: number;
}

export const DEFAULT_PLACEMENT: Placement = { x: 0.5, y: 0.5, scale: 1, rotation: 0 };

// Hand-written readers rather than a schema library: this module ships to the browser, and
// these few shapes do not justify ~20–30 KB of validator. Each builds a fresh object (unknown
// keys dropped) or gives null. Record keys must be option codes, so "__proto__" never is one.

const CODE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const HEX = /^#[0-9A-Fa-f]{6}$/;
const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCode(value: unknown): value is string {
  return typeof value === "string" && value.length <= 64 && CODE.test(value);
}

function isHex(value: unknown): value is string {
  return typeof value === "string" && HEX.test(value);
}

function isUuid(value: unknown): value is string {
  return typeof value === "string" && UUID.test(value);
}

function isText(value: unknown, max: number): value is string {
  return typeof value === "string" && value.length <= max;
}

function isBetween(value: unknown, min: number, max: number): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= min && value <= max;
}

function isPositiveInt(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function isHttpUrl(value: unknown): value is string {
  if (typeof value !== "string" || value.length > 4096) return false;
  try {
    const { protocol } = new URL(value);
    return protocol === "https:" || protocol === "http:";
  } catch {
    return false;
  }
}

function recordOf<T>(value: unknown, item: (entry: unknown) => T | null): Record<string, T> | null {
  if (!isObject(value)) return null;
  const out: Record<string, T> = {};
  for (const [key, entry] of Object.entries(value)) {
    const parsed = item(entry);
    if (!isCode(key) || parsed === null) return null;
    out[key] = parsed;
  }
  return out;
}

function parsePlacement(value: unknown): Placement | null {
  if (!isObject(value)) return null;
  const { x, y, scale, rotation } = value;
  if (!isBetween(x, 0, 1) || !isBetween(y, 0, 1)) return null;
  if (!isBetween(scale, 0, 4) || scale === 0 || !isBetween(rotation, -180, 180)) return null;
  return { x, y, scale, rotation };
}

function parseImage(value: unknown): PlacedImage | null {
  if (!isObject(value)) return null;
  const { zone, uploadId, previewUrl, width, height } = value;
  const placement = parsePlacement(value["placement"]);
  if (!isCode(zone) || !isUuid(uploadId) || !isHttpUrl(previewUrl) || placement === null) {
    return null;
  }
  if (!isPositiveInt(width) || !isPositiveInt(height)) return null;
  return { zone, uploadId, previewUrl, width, height, placement };
}

function parseText(value: unknown): TextEntry | null {
  if (!isObject(value)) return null;
  const { zone, text, colorHex } = value;
  if (!isCode(zone) || !isText(text, 200)) return null;
  if (colorHex !== null && !isHex(colorHex)) return null;
  return { zone, text, colorHex };
}

function parseState(value: unknown): DesignState | null {
  if (!isObject(value)) return null;
  const { variantId, name } = value;
  if (variantId !== null && !isUuid(variantId)) return null;
  if (!isText(name, 120)) return null;
  const choices = recordOf(value["choices"], (entry) => (isCode(entry) ? entry : null));
  const customHex = recordOf(value["customHex"], (entry) => (isHex(entry) ? entry : null));
  const texts = recordOf(value["texts"], parseText);
  const images = recordOf(value["images"], parseImage);
  if (choices === null || customHex === null || texts === null || images === null) return null;
  return { variantId, choices, customHex, texts, images, name };
}

/** The upload route's answer, or null if it is anything else (a problem, say). */
export function parseUploaded(value: unknown): Uploaded | null {
  if (!isObject(value)) return null;
  const { id, width, height } = value;
  const previewUrl = value["preview_url"];
  if (!isUuid(id) || !isHttpUrl(previewUrl)) return null;
  if (!isPositiveInt(width) || !isPositiveInt(height)) return null;
  return { id, previewUrl, width, height };
}

/** A problem response's message, when it has a short one to show. */
export function problemDetail(value: unknown): string | null {
  if (!isObject(value)) return null;
  const { detail } = value;
  return isText(detail, 500) ? detail : null;
}

export function storageKey(productId: string): string {
  return `design:${productId}`;
}

/** Reads a saved state defensively: anything malformed or stale is simply ignored. */
export function parseStoredState(raw: string | null): DesignState | null {
  if (raw === null) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return parseState(parsed);
  } catch {
    return null;
  }
}

/** A sensible start: the first base, and the first swatch of each required choice. */
export function initialState(customizer: Customizer): DesignState {
  const choices: Record<string, string> = {};
  for (const option of customizer.options) {
    const first = option.values[0];
    // Fonts are preselected too, so lettering previews in a real face from the first keystroke.
    if (first !== undefined && (option.is_required || option.kind === "font")) {
      choices[option.code] = first.code;
    }
  }
  return {
    variantId: customizer.variants[0]?.id ?? null,
    choices,
    customHex: {},
    texts: {},
    images: {},
    name: "",
  };
}

/** Drops choices that no longer exist (an option or value removed since the state was saved). */
export function reconcile(customizer: Customizer, state: DesignState): DesignState {
  const byCode = new Map(customizer.options.map((option) => [option.code, option]));
  const zones = new Set(customizer.zones.map((zone) => zone.id));
  const keep = <T>(record: Record<string, T>, ok: (option: PublicOption, item: T) => boolean) =>
    Object.fromEntries(
      Object.entries(record).filter(([optionCode, item]) => {
        const option = byCode.get(optionCode);
        return option !== undefined && ok(option, item);
      }),
    );
  const variantOk = customizer.variants.some((variant) => variant.id === state.variantId);
  return {
    ...state,
    variantId: variantOk ? state.variantId : (customizer.variants[0]?.id ?? null),
    choices: keep(state.choices, (option, value) => option.values.some((v) => v.code === value)),
    customHex: keep(state.customHex, (option) => option.kind === "color"),
    texts: keep(state.texts, (option, entry) => option.kind === "text" && zones.has(entry.zone)),
    images: keep(state.images, (option, image) => option.kind === "image" && zones.has(image.zone)),
  };
}

/** The API's design spec, in the template's option order. */
export function specFrom(customizer: Customizer, state: DesignState): DesignSpec {
  const selections: Selection[] = [];
  for (const option of customizer.options) {
    const choice = state.choices[option.code];
    const custom = state.customHex[option.code];
    const text = state.texts[option.code];
    const image = state.images[option.code];
    switch (option.kind) {
      case "color":
        if (custom !== undefined) {
          selections.push({ kind: "color", option: option.code, custom_hex: custom });
        } else if (choice !== undefined) {
          selections.push({ kind: "color", option: option.code, value: choice });
        }
        break;
      case "material":
      case "font":
        if (choice !== undefined) {
          selections.push({ kind: option.kind, option: option.code, value: choice });
        }
        break;
      case "text":
        if (text !== undefined && text.text.trim() !== "") {
          selections.push({
            kind: "text",
            option: option.code,
            zone: text.zone,
            text: text.text,
            ...(text.colorHex === null ? {} : { color_hex: text.colorHex }),
          });
        }
        break;
      case "image":
        if (image !== undefined) {
          selections.push({
            kind: "image",
            option: option.code,
            zone: image.zone,
            upload_id: image.uploadId,
            placement: image.placement,
          });
        }
        break;
    }
  }
  return { version: 1, selections };
}

/** A saved design's spec back into editor state (images need their signed preview URLs). */
export function stateFromSpec(
  spec: DesignSpec,
  extras: {
    readonly variantId: string | null;
    readonly name: string | null;
    readonly images: readonly components["schemas"]["DesignImage"][];
  },
): DesignState {
  const previews = new Map(extras.images.map((image) => [image.upload_id, image]));
  const state: DesignState = {
    variantId: extras.variantId,
    choices: {},
    customHex: {},
    texts: {},
    images: {},
    name: extras.name ?? "",
  };
  for (const selection of spec.selections) {
    switch (selection.kind) {
      case "color":
        if (selection.custom_hex !== undefined && selection.custom_hex !== null) {
          state.customHex[selection.option] = selection.custom_hex;
        } else if (selection.value !== undefined && selection.value !== null) {
          state.choices[selection.option] = selection.value;
        }
        break;
      case "material":
      case "font":
        state.choices[selection.option] = selection.value;
        break;
      case "text":
        state.texts[selection.option] = {
          zone: selection.zone,
          text: selection.text,
          colorHex: selection.color_hex ?? null,
        };
        break;
      case "image": {
        const preview = previews.get(selection.upload_id);
        if (preview !== undefined) {
          state.images[selection.option] = {
            zone: selection.zone,
            uploadId: selection.upload_id,
            previewUrl: preview.preview_url,
            width: preview.width,
            height: preview.height,
            placement: { ...DEFAULT_PLACEMENT, ...selection.placement },
          };
        }
        break;
      }
    }
  }
  return state;
}

// ---------------------------------------------------------------- canvas geometry

export interface Rect {
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
}

export function zoneRect(zone: Zone, width: number, height: number): Rect {
  return {
    x: zone.x * width,
    y: zone.y * height,
    width: zone.width * width,
    height: zone.height * height,
  };
}

/**
 * Where an image is drawn in its zone: fitted inside the zone ("contain"), scaled, centred on
 * the placement point. Rotation is applied around that centre by the caller.
 */
export function placedRect(
  zone: Rect,
  imageWidth: number,
  imageHeight: number,
  at: Placement,
): Rect {
  const fit = Math.min(zone.width / imageWidth, zone.height / imageHeight) * at.scale;
  const width = imageWidth * fit;
  const height = imageHeight * fit;
  return {
    x: zone.x + at.x * zone.width - width / 2,
    y: zone.y + at.y * zone.height - height / 2,
    width,
    height,
  };
}

/** The largest font size (px) at which every line fits the box, given a width measurer. */
export function fitFontSize(
  lines: readonly string[],
  box: Rect,
  measure: (line: string, size: number) => number,
): number {
  const byHeight = (box.height * 0.8) / Math.max(1, lines.length);
  let size = Math.max(6, Math.floor(byHeight));
  while (size > 6 && lines.some((line) => measure(line, size) > box.width * 0.9)) size -= 1;
  return size;
}

/** What the preview shows, in words, for people who cannot see the canvas. */
export function describeDesign(
  customizer: Customizer,
  state: DesignState,
  side: "front" | "back",
): string {
  const parts: string[] = [];
  for (const option of customizer.options) {
    const choice = state.choices[option.code];
    const value = option.values.find((v) => v.code === choice);
    if (value !== undefined) parts.push(`${option.label}: ${value.label}`);
    const custom = state.customHex[option.code];
    if (custom !== undefined) parts.push(`${option.label}: custom colour ${custom}`);
    const text = state.texts[option.code];
    if (text !== undefined && text.text.trim() !== "") {
      parts.push(`${option.label} “${text.text.trim()}”`);
    }
    if (state.images[option.code] !== undefined) parts.push(`${option.label}: your image`);
  }
  const view = side === "back" ? "Back" : "Front";
  return parts.length === 0
    ? `${view} of ${customizer.name}.`
    : `${view} of ${customizer.name}. ${parts.join("; ")}.`;
}
