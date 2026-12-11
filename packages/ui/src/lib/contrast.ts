import type { HexColor } from "../tokens.ts";

const HEX_PATTERN = /^#[0-9a-f]{6}$/i;

/** Narrows an untrusted string (e.g. an admin-defined swatch) to a 6-digit hex colour. */
export function isHexColor(value: string): value is HexColor {
  return HEX_PATTERN.test(value);
}

function channelToLinear(channel: number): number {
  const srgb = channel / 255;
  return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
}

/** WCAG 2.x relative luminance. */
export function relativeLuminance(hex: HexColor): number {
  if (!isHexColor(hex)) {
    throw new RangeError(`Not a 6-digit hex colour: ${JSON.stringify(hex)}`);
  }
  const red = channelToLinear(Number.parseInt(hex.slice(1, 3), 16));
  const green = channelToLinear(Number.parseInt(hex.slice(3, 5), 16));
  const blue = channelToLinear(Number.parseInt(hex.slice(5, 7), 16));
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

/** WCAG 2.x contrast ratio, from 1 (identical) to 21 (black on white). */
export function contrastRatio(foreground: HexColor, background: HexColor): number {
  const a = relativeLuminance(foreground);
  const b = relativeLuminance(background);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}
