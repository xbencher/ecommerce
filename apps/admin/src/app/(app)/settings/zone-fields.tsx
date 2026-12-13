import type { components } from "@repo/api-client";
import { Checkbox, Input } from "@repo/ui";
import type { ReactNode } from "react";

import { countField } from "@/lib/form-values";
import { rupeesField } from "@/lib/money-input";

type Zone = components["schemas"]["ShippingZone-Output"];
type GstState = components["schemas"]["GstState"];

const MAX_ZONES = 20;

/**
 * One row per saved zone, plus one empty row to add a zone. Clearing a zone's name removes it
 * when the section is saved. No client script: every field posts with the form.
 */
export function ZoneFields({
  zones,
  states,
  disabled,
}: {
  readonly zones: readonly Zone[];
  readonly states: readonly GstState[];
  readonly disabled: boolean;
}): ReactNode {
  const rows: readonly (Zone | null)[] = zones.length < MAX_ZONES ? [...zones, null] : [...zones];
  return (
    <>
      <input type="hidden" name="zone_rows" value={rows.length} />
      {rows.map((zone, i) => {
        const field = (name: string): string => `zone_${String(i)}_${name}`;
        const chosen = new Set(zone?.states ?? []);
        return (
          <fieldset
            key={zone?.name ?? "new"}
            className="flex flex-col gap-4 border border-border p-4"
            disabled={disabled}
          >
            <legend className="px-1 font-medium">
              {zone === null ? "Add a zone" : `Zone: ${zone.name}`}
            </legend>
            <div className="grid gap-4 md:grid-cols-2">
              <Input
                label="Name"
                name={field("name")}
                maxLength={60}
                hint={zone === null ? "Leave empty to add nothing." : "Clear to remove this zone."}
                defaultValue={zone?.name ?? ""}
              />
              <Input
                label="Flat rate (₹)"
                name={field("flat_rate")}
                inputMode="decimal"
                defaultValue={rupeesField(zone?.flat_rate_minor)}
              />
              <Input
                label="Free above (₹)"
                name={field("free_over")}
                inputMode="decimal"
                hint="Empty: never free in this zone."
                defaultValue={rupeesField(zone?.free_over_minor)}
              />
              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="Delivery days, fewest"
                  name={field("transit_days_min")}
                  inputMode="numeric"
                  defaultValue={countField(zone?.transit_days_min)}
                />
                <Input
                  label="Delivery days, most"
                  name={field("transit_days_max")}
                  inputMode="numeric"
                  defaultValue={countField(zone?.transit_days_max)}
                />
              </div>
            </div>
            <details open={zone !== null}>
              <summary className="cursor-pointer">
                States {chosen.size === 0 ? "" : `(${String(chosen.size)} chosen)`}
              </summary>
              <div className="mt-3 grid gap-x-6 sm:grid-cols-2 lg:grid-cols-3">
                {states.map((state) => (
                  <Checkbox
                    key={state.code}
                    label={state.name}
                    name={field("states")}
                    value={state.code}
                    defaultChecked={chosen.has(state.code)}
                  />
                ))}
              </div>
            </details>
          </fieldset>
        );
      })}
    </>
  );
}
