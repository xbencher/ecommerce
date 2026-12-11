export type ClassValue = string | false | null | undefined;

/** Joins class names, skipping falsy values. Variants are typed maps, so no merging is needed. */
export function cx(...values: readonly ClassValue[]): string {
  return values
    .filter((value): value is string => typeof value === "string" && value !== "")
    .join(" ");
}
