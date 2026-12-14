/** Shared look for text inputs and selects: ≥ 44px tall, 16px text (no iOS zoom), 3:1 boundary. */
export const fieldClassName =
  "block min-h-11 w-full rounded-md border border-border-strong bg-field px-4 py-2 text-base text-fg placeholder:text-fg-muted transition-colors duration-fast ease-standard hover:border-fg aria-invalid:border-error disabled:cursor-not-allowed disabled:opacity-50";

export interface FieldIds {
  readonly hintId: string;
  readonly errorId: string;
}

/** aria-describedby value for a field: hint first, then error, or undefined when neither shows. */
export function describedBy(
  ids: FieldIds,
  hint: string | undefined,
  error: string | undefined,
): string | undefined {
  const parts = [hint === undefined ? null : ids.hintId, error === undefined ? null : ids.errorId];
  const value = parts.filter((part): part is string => part !== null).join(" ");
  return value === "" ? undefined : value;
}
