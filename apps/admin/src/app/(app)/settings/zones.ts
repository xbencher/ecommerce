import { toPaise } from "../../../lib/money-input.ts";
import { all, text, whole } from "../../../lib/form-fields.ts";

/** Reading and checking the shipping-zones form (actions.ts posts the result to the API). */

export const MAX_ZONE_ROWS = 21;

export interface ZoneInput {
  readonly name: string;
  readonly states: readonly string[];
  readonly flat_rate_minor: number;
  readonly free_over_minor: number | null;
  readonly transit_days_min: number;
  readonly transit_days_max: number;
}

function paise(form: FormData, name: string): number {
  return toPaise(text(form, name)) ?? Number.NaN;
}

export function readZones(form: FormData): ZoneInput[] {
  const rows = Math.min(whole(form, "zone_rows"), MAX_ZONE_ROWS);
  const zones: ZoneInput[] = [];
  for (let i = 0; i < rows; i += 1) {
    const name = text(form, `zone_${String(i)}_name`);
    // A row left without a name is not a zone: that is how a zone is removed.
    if (name === "") continue;
    zones.push({
      name,
      states: all(form, `zone_${String(i)}_states`),
      flat_rate_minor: paise(form, `zone_${String(i)}_flat_rate`),
      free_over_minor:
        text(form, `zone_${String(i)}_free_over`) === ""
          ? null
          : paise(form, `zone_${String(i)}_free_over`),
      transit_days_min: whole(form, `zone_${String(i)}_transit_days_min`),
      transit_days_max: whole(form, `zone_${String(i)}_transit_days_max`),
    });
  }
  return zones;
}

/** Overlaps and repeated names, named plainly (the API refuses them too). */
export function zoneConflict(
  zones: readonly ZoneInput[],
  stateName: (code: string) => string,
): string | null {
  const owner = new Map<string, string>();
  const names = new Set<string>();
  for (const { name, states } of zones) {
    const key = name.toLocaleLowerCase("en-IN");
    if (names.has(key)) return `Two zones are named “${name}”. Give each zone its own name.`;
    names.add(key);
    if (states.length === 0) return `Choose at least one state for “${name}”.`;
    for (const code of states) {
      const other = owner.get(code);
      if (other !== undefined) {
        return `${stateName(code)} is in both “${other}” and “${name}”. A state can be in one zone only.`;
      }
      owner.set(code, name);
    }
  }
  return null;
}
