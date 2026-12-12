/** Rupee amounts typed by admins <-> integer paise stored by the API (ADR 0009). */
const RUPEES = /^(\d{1,9})(?:\.(\d{1,2}))?$/;

/** "45,000.5" -> 4500050 paise, by string arithmetic (never floats); null if not money. */
export function toPaise(value: string): number | null {
  const match = RUPEES.exec(value.replaceAll(",", "").trim());
  if (match === null) return null;
  const [, whole = "0", fraction = ""] = match;
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}

/** 4500050 -> "45000.50", for an editable input. */
export function toRupees(paise: number): string {
  return `${String(Math.trunc(paise / 100))}.${String(paise % 100).padStart(2, "0")}`;
}

/** Optional paise as an input's default value (empty when unset). */
export function rupeesField(paise: number | null | undefined): string {
  return paise === null || paise === undefined ? "" : toRupees(paise);
}
