/**
 * Values typed into admin forms <-> what the API stores: shop times in India time, and
 * percentages as basis points. String arithmetic only, never floats.
 */

const LOCAL = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/;
const IST_OFFSET_MINUTES = 330;
const PERCENT = /^(\d{1,3})(?:\.(\d{1,2}))?$/;

/** A `datetime-local` value, read as India time: "2026-12-20T10:00" -> ISO with +05:30. */
export function fromIndiaTime(value: string): string | null {
  const match = LOCAL.exec(value.trim());
  if (match === null) return null;
  const [, year, month, day, hour, minute] = match.map(Number);
  if (year === undefined || month === undefined || day === undefined) return null;
  if (hour === undefined || minute === undefined) return null;
  const check = new Date(Date.UTC(year, month - 1, day, hour, minute));
  if (check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day || hour > 23) return null;
  return `${value.trim()}:00+05:30`;
}

/** An instant from the API, as a `datetime-local` value in India time. */
export function toIndiaTime(iso: string): string {
  const shifted = new Date(new Date(iso).getTime() + IST_OFFSET_MINUTES * 60_000);
  return shifted.toISOString().slice(0, 16);
}

/** "12.5" -> 1250 basis points; null unless between 0.01% and 100%. */
export function toBasisPoints(value: string): number | null {
  const match = PERCENT.exec(value.trim().replace(/%$/, ""));
  if (match === null) return null;
  const [, whole = "0", fraction = ""] = match;
  const bps = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return bps >= 1 && bps <= 10_000 ? bps : null;
}

/** 1250 -> "12.5", for an editable input. */
export function fromBasisPoints(bps: number): string {
  const whole = Math.trunc(bps / 100);
  const fraction = String(bps % 100)
    .padStart(2, "0")
    .replace(/0+$/, "");
  return fraction === "" ? String(whole) : `${String(whole)}.${fraction}`;
}

/** An optional instant as an input's default value (empty when unset). */
export function indiaTimeField(iso: string | null | undefined): string {
  return iso === null || iso === undefined ? "" : toIndiaTime(iso);
}

/** An optional whole number as an input's default value (empty when unset). */
export function countField(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}
