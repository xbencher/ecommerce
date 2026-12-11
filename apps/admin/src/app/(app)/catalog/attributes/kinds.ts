/** Labels for attribute kinds, shared by the list and editor. */
export const KIND_LABELS: Readonly<Record<string, string>> = {
  select: "Single choice",
  multiselect: "Multiple choice",
  text: "Text",
  number: "Number",
  boolean: "Yes / no",
  color: "Colour",
};

/** Kinds whose values are a fixed list managed on the attribute. */
export const VALUED_KINDS: ReadonlySet<string> = new Set(["select", "multiselect", "color"]);
