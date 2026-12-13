import { toPaise } from "./money-input.ts";

/** Reading posted form fields: pure, so server actions and unit tests share them. */

export function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

/** Empty means "not set": null, so PATCH clears the field. */
export function optional(form: FormData, name: string): string | null {
  const value = text(form, name);
  return value === "" ? null : value;
}

export function checked(form: FormData, name: string): boolean {
  return form.get(name) === "on";
}

export function all(form: FormData, name: string): string[] {
  return form.getAll(name).filter((value): value is string => typeof value === "string");
}

/** A rupee field: absent when the admin cannot see prices, null when left empty. */
export function money(form: FormData, field: string): number | null | undefined {
  if (!form.has(field)) return undefined;
  const value = text(form, field);
  if (value === "") return null;
  return toPaise(value) ?? Number.NaN;
}

/** A whole number typed into a field; NaN (refused by the schema) when it is not one. */
export function whole(form: FormData, field: string): number {
  const value = text(form, field);
  return /^\d{1,9}$/.test(value) ? Number(value) : Number.NaN;
}
