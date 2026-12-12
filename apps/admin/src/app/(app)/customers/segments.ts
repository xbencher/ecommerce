import type { Schemas } from "@/lib/admin-api";

export type Segment = Schemas["CustomerSummary"]["segments"][number];

export const SEGMENTS: Record<Segment, string> = {
  new: "New (no orders)",
  first_order: "First order",
  repeat: "Repeat",
  high_value: "High value",
  dormant: "Dormant (180 days)",
  blocked: "Blocked",
};

export const SEGMENT_KEYS: readonly Segment[] = [
  "new",
  "first_order",
  "repeat",
  "high_value",
  "dormant",
  "blocked",
];
