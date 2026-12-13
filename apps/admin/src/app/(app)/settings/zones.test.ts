import { describe, expect, it } from "vitest";

import { readZones, zoneConflict } from "./zones.ts";

function form(entries: readonly (readonly [string, string])[]): FormData {
  const data = new FormData();
  for (const [name, value] of entries) data.append(name, value);
  return data;
}

const names = new Map([
  ["18", "Assam"],
  ["35", "Andaman and Nicobar Islands"],
]);
const nameOf = (code: string): string => names.get(code) ?? code;

describe("readZones", () => {
  it("reads named rows, skips unnamed ones and converts rupees to paise", () => {
    const zones = readZones(
      form([
        ["zone_rows", "2"],
        ["zone_0_name", " North-east "],
        ["zone_0_states", "18"],
        ["zone_0_states", "13"],
        ["zone_0_flat_rate", "499"],
        ["zone_0_free_over", ""],
        ["zone_0_transit_days_min", "5"],
        ["zone_0_transit_days_max", "9"],
        ["zone_1_name", ""],
        ["zone_1_states", "35"],
      ]),
    );
    expect(zones).toEqual([
      {
        name: "North-east",
        states: ["18", "13"],
        flat_rate_minor: 49_900,
        free_over_minor: null,
        transit_days_min: 5,
        transit_days_max: 9,
      },
    ]);
  });

  it("never reads more rows than zones allowed", () => {
    expect(readZones(form([["zone_rows", "100000"]]))).toEqual([]);
  });
});

describe("zoneConflict", () => {
  const zone = (name: string, states: string[]) => ({
    name,
    states,
    flat_rate_minor: 0,
    free_over_minor: null,
    transit_days_min: 1,
    transit_days_max: 2,
  });

  it("names a state that is in two zones", () => {
    expect(zoneConflict([zone("North-east", ["18"]), zone("Assam", ["18"])], nameOf)).toBe(
      "Assam is in both “North-east” and “Assam”. A state can be in one zone only.",
    );
  });

  it("refuses repeated names, whatever their case, and zones without states", () => {
    expect(zoneConflict([zone("Islands", ["35"]), zone("islands", ["31"])], nameOf)).toMatch(
      /Two zones are named/,
    );
    expect(zoneConflict([zone("Islands", [])], nameOf)).toMatch(/at least one state/);
  });

  it("accepts separate zones", () => {
    expect(zoneConflict([zone("North-east", ["18"]), zone("Islands", ["35"])], nameOf)).toBeNull();
  });
});
