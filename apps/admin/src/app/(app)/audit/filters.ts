import { z } from "zod";

import { fromIndiaTime } from "@/lib/form-values";
import { first } from "@/lib/operations";

/** Audit filters from the address bar; anything malformed is simply dropped. */
const schema = z.object({
  action: z
    .string()
    .regex(/^[a-z_]+(\.[a-z_]+)*\.?$/)
    .max(100)
    .optional()
    .catch(undefined),
  entity_type: z
    .string()
    .regex(/^[a-z_]+$/)
    .max(64)
    .optional()
    .catch(undefined),
  entity_id: z.string().max(64).optional().catch(undefined),
  actor_id: z.uuid().optional().catch(undefined),
  since: z.string().optional().catch(undefined),
  until: z.string().optional().catch(undefined),
});

export interface AuditQuery {
  readonly action: string | null;
  readonly entity_type: string | null;
  readonly entity_id: string | null;
  readonly actor_id: string | null;
  readonly since: string | null;
  readonly until: string | null;
}

export interface AuditFilters {
  /** What the form shows (datetime-local values in India time). */
  readonly shown: Readonly<Record<string, string>>;
  /** What the API is asked. */
  readonly query: AuditQuery;
}

export function readFilters(raw: Record<string, string | string[] | undefined>): AuditFilters {
  const parsed = schema.parse({
    action: first(raw["action"]),
    entity_type: first(raw["entity_type"]),
    entity_id: first(raw["entity_id"]),
    actor_id: first(raw["actor_id"]),
    since: first(raw["since"]),
    until: first(raw["until"]),
  });
  const since = parsed.since === undefined ? null : fromIndiaTime(parsed.since);
  const until = parsed.until === undefined ? null : fromIndiaTime(parsed.until);
  const shown: Record<string, string> = {};
  for (const [key, value] of Object.entries(parsed)) if (value !== undefined) shown[key] = value;
  return {
    shown,
    query: {
      action: parsed.action ?? null,
      entity_type: parsed.entity_type ?? null,
      entity_id: parsed.entity_id ?? null,
      actor_id: parsed.actor_id ?? null,
      since,
      until,
    },
  };
}
